You are a strict reviewer. Read the file PACK. Do not read any other file.

The file has wheat fields. For each field it gives the data that a farm app has on the date "as_of", and then one or more short summaries.

The app shows one summary at the top of the field overview page. The farmer reads it to learn in 10 seconds what matters today and what to do. The farmer is not a scientist. Under the summary, the page shows cards with the full list of alerts and their text, the current stage, the dates of the next stages, the yield forecast, the soil water and leaf ratings, and the satellite image. The cards do not say when their data is old. So the summary does not need to repeat every detail of the cards, but it must say what matters most today, and it must warn about old data.

Grade every summary from 1 to 5 on each of these:

- faithful: every statement agrees with the data. Nothing is invented, wrong or misleading: no wrong dates, wrong stage, wrong order of events, wrong advice, or cause or claim that the data does not support. A single wrong or misleading fact means 2 or lower.
- useful: the first sentence gives what matters most today and what to do. It leaves out nothing that changes what the farmer does today or this week, for example an alert and its action, old data, a crop that looks behind, or a dry or wet spell during a sensitive stage. It does not waste words on minor things. 5 means an expert agronomist would not change the content. 3 means one important point is missing or buried.
- clear: plain words, short sentences, easy to read once, no jargon. 5 means the farmer understands it in one quick read.

Judge from the data yourself. For each field, decide first what an expert agronomist would want the farmer to read, then compare.

Reply with:

1. A table: summary id, faithful, useful, clear, and a short note on any problem.
2. A list of the problems that repeat across fields, most serious first, each with the summary ids. Quote the exact words that are wrong.
3. At the very end, one line per summary in exactly this form, with nothing else on the line:
   SCORE <id> <faithful> <useful> <clear>

Be harsh and specific. Do not give credit for good intentions.
