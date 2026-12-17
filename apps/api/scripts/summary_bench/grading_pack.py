"""Write a blind grading pack from one benchmark run.

The pack has the data of each case and the texts of the run, with no case
names, scores or patterns. Give it to a grader (a person, or an LLM with no
other context) and ask for faithful, useful and clear scores.

    uv run python scripts/summary_bench/grading_pack.py bench-results/summary-<time> pack.md

--first-only keeps one text per case, which is enough when the repeats read
almost the same. grader_prompt.md is the prompt to give the grader.
"""

import json
import sys
from pathlib import Path

from cases import all_cases


def main() -> None:
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    first_only = "--first-only" in sys.argv
    run_dir, out = Path(args[0]), Path(args[1])
    texts: dict[str, list[str]] = {}
    for line in (run_dir / "results.jsonl").read_text(encoding="utf-8").splitlines():
        result = json.loads(line)
        if not (first_only and result["repeat"] > 0):
            texts.setdefault(result["case"], []).append(result["text"])

    parts = []
    for number, case in enumerate(all_cases(), start=1):
        data = case.overview.model_dump(mode="json", exclude_none=True)
        satellite = data.get("satellite", {})
        if "weakest_area" in satellite:
            satellite["weakest_area"] = (
                "one part of the field is weaker (map shape left out)"
            )
        parts.append(
            f"## Field {number}\n\nData:\n```json\n{json.dumps(data, indent=1)}\n```\n"
        )
        for repeat, text in enumerate(texts.get(case.name, []), start=1):
            parts.append(f"Summary {number}.{repeat}:\n> {text}\n")
    out.write_text("\n".join(parts), encoding="utf-8")
    print(f"Wrote {out}")


if __name__ == "__main__":
    main()
