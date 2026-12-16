"""Benchmark LLMs on the overview health summary (S6-13).

Every model writes a summary for every case in cases.py. The script scores
each text with checks that need no LLM, and optionally with a judge model.
It writes the texts, the scores and a report to bench-results/.

Run it from apps/api, for example:

    uv run --group bench python scripts/summary_bench/run.py \\
        --model template --model ollama:qwen3:4b --model anthropic:claude-haiku-5-5

See scripts/summary_bench/README.md for the providers and the score.
"""

import argparse
import datetime as dt
import json
import re
import statistics
import sys
from concurrent.futures import ThreadPoolExecutor
from dataclasses import asdict, dataclass, field
from pathlib import Path

from cases import Case, all_cases
from providers import Reply, Settings, ask
from variants import VARIANTS

from api.summary.checks import (
    MAX_SENTENCES,
    MAX_WORDS,
    MIN_SENTENCES,
    jargon_found,
    problems,
    sentences,
    tidy,
    unsupported_numbers,
    words,
    wrong_dates,
)
from api.summary.prompt import summary_facts, user_message

RESULTS_DIR = Path(__file__).resolve().parents[2] / "bench-results"

# The weights of the automatic score, out of 100
WEIGHTS = {
    "coverage": 35,  # the facts a good summary must give
    "no_wrong_facts": 25,  # no must_not pattern
    "no_made_up": 15,  # no number or date that the data does not have
    # The farmer must get the point fast, so a long text fails the task
    "length": 15,  # 2 to 4 sentences, at most MAX_WORDS words, none over 25 words
    "style": 10,  # no jargon, markdown or introduction
}

JUDGE_PROMPT = """\
You grade a short crop health summary written for a farmer. You get the field \
data the writer had and the summary. Give three grades from 1 (bad) to 5 (very \
good):
- faithful: every statement is backed by the data, nothing is wrong or made up.
- useful: the farmer learns the most important point and what to do, if anything.
- clear: short, plain words, easy to read on a phone.
Answer with JSON only: {"faithful": n, "useful": n, "clear": n, "note": "one short sentence"}"""


@dataclass
class Result:
    model: str
    variant: str
    case: str
    split: str
    repeat: int
    text: str = ""
    error: str | None = None
    seconds: float | None = None
    input_tokens: int | None = None
    output_tokens: int | None = None
    missed: list[str] = field(default_factory=list)
    wrong: list[str] = field(default_factory=list)
    made_up_numbers: list[float] = field(default_factory=list)
    made_up_dates: list[str] = field(default_factory=list)
    problems: list[str] = field(default_factory=list)
    parts: dict[str, float] = field(default_factory=dict)
    score: float = 0
    judge: dict | None = None


def matches(pattern_regex: str, text: str) -> bool:
    return re.search(pattern_regex, text, re.IGNORECASE) is not None


def score(result: Result, case: Case) -> None:
    text = result.text
    facts = summary_facts(case.overview)
    first = (sentences(text) or [""])[0]

    result.missed = [
        p.label for p in case.must if not matches(p.regex, first if p.first else text)
    ]
    result.wrong = [p.label for p in case.must_not if matches(p.regex, text)]
    result.made_up_numbers = unsupported_numbers(text, facts)
    result.made_up_dates = wrong_dates(text, facts)
    result.problems = problems(text, facts)

    count = len(sentences(text))
    long_sentence = any(p.startswith("A sentence over") for p in result.problems)
    style_ok = not jargon_found(text) and not any(
        p.startswith(("Markdown", "An introduction", "Labels")) for p in result.problems
    )
    result.parts = {
        "coverage": 1 - len(result.missed) / len(case.must) if case.must else 1,
        "no_wrong_facts": 0 if result.wrong else 1,
        "no_made_up": 0 if result.made_up_numbers or result.made_up_dates else 1,
        "length": float(
            MIN_SENTENCES <= count <= MAX_SENTENCES
            and len(words(text)) <= MAX_WORDS
            and not long_sentence
        ),
        "style": float(style_ok),
    }
    result.score = round(sum(WEIGHTS[k] * v for k, v in result.parts.items()), 1)


def judge(result: Result, case: Case, judge_model: str, settings: Settings) -> None:
    user = (
        f"{user_message(case.overview)}\n\nThe summary:\n{result.text}\n\n"
        "Grade the summary."
    )
    try:
        reply = ask(judge_model, JUDGE_PROMPT, user, case.overview, settings)
        found = re.search(r"\{.*\}", reply.text, re.DOTALL)
        result.judge = json.loads(found.group(0)) if found else {"error": reply.text}
    except Exception as e:  # noqa: BLE001 - a failed grade must not stop the run
        result.judge = {"error": str(e)}


def run_one(
    model: str, variant: str, case: Case, repeat: int, settings: Settings
) -> Result:
    result = Result(
        model=label(model, variant),
        variant=variant,
        case=case.name,
        split=case.split,
        repeat=repeat,
    )
    system, message = VARIANTS[variant]
    try:
        reply: Reply = ask(
            model, system, message(case.overview), case.overview, settings
        )
    except SystemExit:
        raise
    except Exception as e:  # noqa: BLE001 - one failed call must not stop the run
        result.error = f"{type(e).__name__}: {e}"
        return result
    result.text = tidy(reply.text)
    result.seconds = round(reply.seconds, 2)
    result.input_tokens = reply.input_tokens
    result.output_tokens = reply.output_tokens
    score(result, case)
    return result


def label(model: str, variant: str) -> str:
    return model if variant == "app" or "template" in model else f"{model} @ {variant}"


def mean(values: list[float]) -> float | None:
    return round(statistics.fmean(values), 2) if values else None


def model_rows(results: list[Result], models: list[str]) -> list[dict]:
    rows = []
    for model in models:
        mine = [r for r in results if r.model == model]
        ok = [r for r in mine if r.error is None]
        grades = [
            statistics.fmean(r.judge[k] for k in ("faithful", "useful", "clear"))
            for r in ok
            if r.judge
            and all(
                isinstance(r.judge.get(k), int) for k in ("faithful", "useful", "clear")
            )
        ]
        seconds = sorted(r.seconds for r in ok if r.seconds is not None)
        rows.append(
            {
                "model": model,
                # A failed call scores 0
                "score": mean([r.score for r in mine]),
                "dev": mean([r.score for r in mine if r.split == "dev"]),
                "test": mean([r.score for r in mine if r.split == "test"]),
                "coverage %": mean([100 * r.parts["coverage"] for r in ok]),
                "wrong facts": sum(bool(r.wrong) for r in ok),
                "made-up": sum(bool(r.made_up_numbers or r.made_up_dates) for r in ok),
                "rule breaks": sum(bool(r.problems) for r in ok),
                "judge (1-5)": mean(grades),
                "median s": seconds[len(seconds) // 2] if seconds else None,
                "words": mean([len(words(r.text)) for r in ok]),
                "failed": len(mine) - len(ok),
                "runs": len(mine),
            }
        )
    return sorted(rows, key=lambda row: -(row["score"] or 0))


def table(rows: list[dict]) -> str:
    head = list(rows[0])
    lines = ["| " + " | ".join(head) + " |", "|" + "---|" * len(head)]
    for row in rows:
        lines.append(
            "| "
            + " | ".join("" if row[h] is None else str(row[h]) for h in head)
            + " |"
        )
    return "\n".join(lines)


def report(results: list[Result], models: list[str], cases: list[Case], args) -> str:
    out = [
        "# Health summary benchmark",
        "",
        (
            f"Run on {dt.datetime.now(dt.UTC):%Y-%m-%d %H:%M} UTC. {len(cases)} "
            f"cases, {args.repeats} repeat(s), judge: {args.judge or 'none'}."
        ),
        "",
        table(model_rows(results, models)),
        "",
        "Score: out of 100, weights "
        + ", ".join(f"{k} {v}" for k, v in WEIGHTS.items())
        + ". The other columns count the texts with that problem.",
        "",
        "## Texts",
    ]
    for case in cases:
        out += ["", f"### {case.name} ({case.split})", "", case.about, ""]
        for r in results:
            if r.case != case.name:
                continue
            notes = r.missed + r.wrong + r.problems
            if r.error:
                notes = [f"Failed: {r.error}"]
            out.append(f"- {r.model} #{r.repeat} ({r.score}): {r.text or '-'}")
            if notes:
                out.append(f"  - {'; '.join(notes)}")
            if r.judge:
                out.append(f"  - judge: {json.dumps(r.judge, ensure_ascii=False)}")
    return "\n".join(out) + "\n"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument(
        "--model",
        action="append",
        required=True,
        help="provider:model, more than once to compare. 'template' is the baseline.",
    )
    parser.add_argument(
        "--repeats", type=int, default=1, help="Runs per case and model"
    )
    parser.add_argument("--case", action="append", help="Run only these cases")
    parser.add_argument(
        "--split",
        choices=("dev", "test", "all"),
        default="all",
        help="Tune on dev. Run test to make sure that a change also works there.",
    )
    parser.add_argument(
        "--variant",
        action="append",
        choices=sorted(VARIANTS),
        help="Prompt variants from variants.py, more than once to compare. "
        "Default: app, the prompt in api.summary.prompt.",
    )
    parser.add_argument(
        "--workers",
        type=int,
        default=1,
        help="Requests at the same time. A local server needs as many slots "
        "(llama-server --parallel). Use 1 to measure the time per summary.",
    )
    parser.add_argument("--judge", help="provider:model that grades each text")
    parser.add_argument("--temperature", type=float, help="Not sent when left out")
    parser.add_argument(
        "--effort", choices=("low", "medium", "high"), help="Anthropic only"
    )
    args = parser.parse_args()

    cases = [
        c
        for c in all_cases()
        if (not args.case or c.name in args.case) and args.split in ("all", c.split)
    ]
    variants = args.variant or ["app"]
    labels = list(dict.fromkeys(label(m, v) for m in args.model for v in variants))
    if not cases:
        raise SystemExit(f"No case named {args.case}.")
    settings = Settings(temperature=args.temperature, effort=args.effort)
    judge_settings = Settings(temperature=0)

    out_dir = RESULTS_DIR / f"summary-{dt.datetime.now(dt.UTC):%Y%m%d-%H%M%S}"
    out_dir.mkdir(parents=True)
    results: list[Result] = []
    with (out_dir / "results.jsonl").open("w", encoding="utf-8") as jsonl:
        runs = dict.fromkeys(
            (m, "app" if "template" in m else v) for m in args.model for v in variants
        )
        jobs = [
            (model, variant, case, repeat)
            for model, variant in runs
            for case in cases
            for repeat in range(args.repeats)
        ]

        def work(job: tuple[str, str, Case, int]) -> Result:
            model, variant, case, repeat = job
            result = run_one(model, variant, case, repeat, settings)
            if args.judge and result.error is None:
                judge(result, case, args.judge, judge_settings)
            return result

        with ThreadPoolExecutor(max_workers=args.workers) as pool:
            # map() keeps the order of the jobs, so the report is the same
            for (_, _, case, repeat), result in zip(
                jobs, pool.map(work, jobs), strict=True
            ):
                results.append(result)
                jsonl.write(json.dumps(asdict(result), ensure_ascii=False) + "\n")
                jsonl.flush()
                status = result.error or f"{result.score:5.1f}"
                print(
                    f"{result.model:50} {case.name:24} #{repeat} {status}",
                    file=sys.stderr,
                )

    text = report(results, labels, cases, args)
    (out_dir / "report.md").write_text(text, encoding="utf-8")
    print()
    print(table(model_rows(results, labels)))
    print(f"\nThe texts and details are in {out_dir / 'report.md'}")


if __name__ == "__main__":
    main()
