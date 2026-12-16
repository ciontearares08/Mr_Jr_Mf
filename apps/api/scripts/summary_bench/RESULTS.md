# Model comparison, 16 December 2026

This file compares three small local models on the overview health summary. The team has not chosen a model yet.

## How we tested

All three models ran in llama-server on one local GPU, with thinking off and temperature 0.3. Each model wrote 170 summaries: 17 cases, 10 times each. The prompt and the facts are the app ones in `api.summary`, at the state of 16 December.

Three LLM graders with no other context scored the first text of each case from 1 to 5. The table gives the median of the 3 graders. Each grade comes from only 17 texts, so a difference under about 0.2 can be noise.

"Falls back" is the share of texts that `api.summary.checks.problems()` rejects. The app then shows the template text. Today's limits are 4 sentences, 70 words and 25 words per sentence. The looser limits are 5 sentences, 90 words and 30 words per sentence. They fit a summary that the farmer can expand.

## Results

| | Qwen3.5 2B | LFM3 1.7B | Gemma 4 E2B |
|---|---|---|---|
| File | `Qwen3.5-2B-Q8_0.gguf`, 2.0 GB | `LFM3-1.7B-Q8_0.gguf`, 1.8 GB | `gemma-4-E2B_q4_0-it.gguf`, 3.3 GB |
| Faithful | 4.94 | 4.82 | 4.94 |
| Useful | 4.47 | 4.71 | 4.06 |
| Clear | 4.65 | 4.41 | 4.65 |
| Texts with a median of 3 or lower | 3 | 1 | 4 |
| Benchmark score | about 98.4 | about 97.7 | 92.9 |
| Coverage of required facts | about 96% | about 99% | 88.5% |
| Wrong facts or made-up values | 0 | 0 | 0 |
| Falls back, today's limits | 0% | 14% | 21% |
| Falls back, looser limits | 0% | 0% | 0% |
| Median time per summary | 3.4 s | 5.4 s | 3.4 s |

The template text scores 71.7 on the benchmark.

Qwen was graded before two prompt changes: the rule "End every sentence with a full stop" and the action "Decide whether to irrigate". Its benchmark score did not change after them, but its grades were not measured again.

## What each model does

Qwen keeps to the length limits. Sometimes it leaves out a fact, for example the note about old data in the cases with many facts. No check finds a missing fact, so the farmer gets a shorter text.

LFM keeps the most facts. It writes longer texts and sometimes clipped grammar, for example "Urgent decide whether to irrigate". It made the one serious error of the three: "Data are 9 days old." in a case where the alerts and the weather were fresh. LFM also writes a draft, then `</think>`, then the final text, even with thinking off. The app must remove the draft, as `strip_thinking()` does in the benchmark. A thinking budget did not make LFM better: 97.1 with 256 tokens, and slower.

Gemma makes almost no errors, but it leaves out the most. It did not warn about old data in 3 of 17 texts, and it gave no harvest action in the near-harvest case. It writes 5 short sentences in the quiet-field cases.

## Open decision

- Keep Qwen with today's limits.
- Use LFM with an expandable summary, the looser limits, and a check that rejects a bare "Data are N days old".

The app code works with any of the three. The model is a setting, so the team can change it later.
