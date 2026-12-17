# Health summary benchmark

This benchmark compares LLMs on one task: write the health summary at the top of the overview page. The summary is 2 to 4 sentences for a farmer. The benchmark helps the team pick an existing model without fine-tuning.

## What it does

Each model writes a summary for each case in `cases.py`. A case is one overview with a known situation. Examples are a critical dry-soil alert, a field that is not sown yet, and data that is out of date. The model gets the same prompt that the app uses (`api.summary.prompt`).

The app does not give the LLM the raw data. The code in `api.summary.facts` picks the facts, puts them in order of importance, and writes each fact as a plain sentence. It also decides what the farmer must do. The LLM only joins the sentences into a short text. With this design, Qwen3.5 2B scored about 98, against 79 when it got all the data as JSON.

The prompt has no example summary. With an example, the model copied the made-up dates of the example into about 1 text in 170.

The cases are in two sets. Tune on the `dev` cases. The `test` cases are held out: run them to make sure that a change also works on cases that it was not tuned on. Two stress cases have more facts than 4 sentences can hold, and they still fail in part.

The script scores every text with checks that need no LLM:

| Part | Weight | Test |
|---|---|---|
| coverage | 35 | The text gives the facts that the case requires, for example the next stage, the alert action, and which data is old and how old. |
| no wrong facts | 25 | The text does not match a pattern of a wrong fact, for example irrigation advice during waterlogging. |
| no made-up numbers | 15 | Every number in the text comes from the data, a date in the data, or a day count to such a date. |
| length | 15 | 2 to 4 sentences, 70 words at most, no sentence over 25 words. |
| style | 10 | No technical words (LAI, NDVI, Zadoks), no markdown, no introduction. |

The provider `template` is the text that the app shows now (`field_summary()`). If an LLM does not score higher than the template, do not add it to the app.

You can also add a judge model with `--judge`. The judge grades each text from 1 to 5 for faithful, useful and clear. Use a strong model as the judge, and do not use a model that is also in the comparison.

## Run it

Run all commands from `apps/api`. The `bench` dependency group adds the Anthropic SDK.

```bash
uv sync --group bench
```

To get the baseline score of the template, run the script with no LLM:

```bash
uv run python scripts/summary_bench/run.py --model template
```

To compare models, give `--model` once for each model:

```bash
uv run --group bench python scripts/summary_bench/run.py --model template --model ollama:qwen3:4b --model anthropic:claude-haiku-5-5 --repeats 3
```

The script prints a table, best score first. It writes `report.md` with every text and its problems, and `results.jsonl` with all the details, to `bench-results/summary-<time>/`. Git ignores that folder.

Read the texts in `report.md`, not only the scores. The patterns in `cases.py` are strict, so a good text can miss a pattern. If that happens, add the wording to the pattern.

## Providers

You name a model as `provider:model`. The model name is the name that the provider uses.

| Provider | API key variable | Notes |
|---|---|---|
| `template` | none | The current template, no model name. |
| `anthropic` | `ANTHROPIC_API_KEY` | Uses the Anthropic SDK. `--effort low` sets the effort. |
| `ollama` | none | Local models. If Ollama is not on `localhost:11434`, set `OLLAMA_URL`. |
| `openai` | `OPENAI_API_KEY` | |
| `gemini` | `GEMINI_API_KEY` | The OpenAI-compatible Gemini endpoint. |
| `groq` | `GROQ_API_KEY` | Fast hosted open models. |
| `openrouter` | `OPENROUTER_API_KEY` | One key for many models. |
| `mistral` | `MISTRAL_API_KEY` | |
| `custom` | `CUSTOM_LLM_API_KEY` | Any OpenAI-compatible server. Set `CUSTOM_LLM_URL` to its base URL, for example `http://localhost:8000/v1`. |

Other options:

- `--repeats 3` runs each case 3 times. LLM output changes between runs, so use at least 3 before you decide.
- `--case drought_critical` runs only that case. You can give it more than once.
- `--temperature 0.2` sends a temperature. Some models reject it, so the script sends none by default.
- `--variant facts2` uses a prompt variant from `variants.py`. Give it more than once to compare. `app` is the app prompt, and `json` is the first app prompt.
- `--split test` runs only the held-out cases.
- `--workers 8` sends 8 requests at the same time. A local server must accept that many, for example `llama-server -np 8`. With 8 workers, Qwen3.5 2B does 170 runs in about 1.5 minutes on one GPU.

## Grade the texts blind

The pattern checks cannot judge all of a text. To find what they miss, give the texts to a grader that knows nothing about the benchmark. The grader can be a person or an LLM with no other context. First, write a pack with the data and the texts, with no case names or scores. `--first-only` keeps only the first text of each case, so the pack stays short:

```bash
uv run python scripts/summary_bench/grading_pack.py bench-results/summary-<time> pack.md --first-only
```

`grader_prompt.md` is the full instruction for the grader. It tells the grader what the overview page shows, so that the grader does not ask the summary to repeat the cards. It also asks for one `SCORE <id> <faithful> <useful> <clear>` line for each text.

One grader is not steady: two graders can differ by one point on the same text. Use 3 graders and take the median. Save the reply of each grader to a text file, then run:

```bash
uv run python scripts/summary_bench/grade_scores.py grader1.txt grader2.txt grader3.txt
```

The script prints the mean of each grader, the median of the graders, and the texts with a median of 3 or lower. Add each real problem that the graders find as a pattern in `cases.py`, so the benchmark catches it the next time. Most of the rules in `api.summary.facts` came from such grading rounds.

## Cost

One summary uses about 400 input tokens and fewer than 150 output tokens. A full run is 17 cases, so 51 calls with `--repeats 3`. With a small hosted model, a full run costs much less than one cent. The judge doubles the number of calls.

## Choose a model

Look at these results, in this order:

1. Made-up numbers and wrong facts must be 0 or close to 0. A farmer acts on the text.
2. The score must be clearly higher than the template.
3. The median time must be short enough for the overview page. If it is not, the app can make the summary in the worker after each job and store it.
4. The price per summary, or the server cost for a local model on Cloud Run.

In the app, run `api.summary.checks.problems()` on each LLM text. If it finds a problem, show the template text instead. The `source` field of `HealthSummary` tells the page which text it shows.

## Add a case

Add a function to `cases.py` that changes the parts of `base()` that the case tests. Then add it to `all_cases()`. Give each fact that the summary must state a `Pattern` in `must`. Give each wrong statement a `Pattern` in `must_not`. Run the template on the new case first, to make sure that the case builds.
