"""Combine the SCORE lines of several blind graders.

Save each grader's reply to a text file, then run:

    uv run python scripts/summary_bench/grade_scores.py grader1.txt grader2.txt grader3.txt

The script prints the mean of each grader and, for each summary, the median of
the graders. The median is steadier than one grader.
"""

import re
import statistics
import sys
from pathlib import Path

PARTS = ("faithful", "useful", "clear")
SCORE = re.compile(r"^\s*SCORE\s+(\S+)\s+([1-5])\s+([1-5])\s+([1-5])\s*$", re.MULTILINE)


def main() -> None:
    graders = []
    for name in sys.argv[1:]:
        found = SCORE.findall(Path(name).read_text(encoding="utf-8"))
        scores = {sid: tuple(int(v) for v in values) for sid, *values in found}
        graders.append(scores)
        means = [statistics.mean(s[i] for s in scores.values()) for i in range(3)]
        print(
            f"{name}: "
            + ", ".join(f"{p} {m:.2f}" for p, m in zip(PARTS, means, strict=True))
        )

    ids = sorted(
        {sid for g in graders for sid in g},
        key=lambda s: [int(x) for x in s.split(".")],
    )
    medians = {
        sid: [
            statistics.median(g[sid][i] for g in graders if sid in g) for i in range(3)
        ]
        for sid in ids
    }
    means = [statistics.mean(m[i] for m in medians.values()) for i in range(3)]
    print(
        "median of graders: "
        + ", ".join(f"{p} {m:.2f}" for p, m in zip(PARTS, means, strict=True))
    )
    low = [sid for sid, m in medians.items() if min(m) <= 3]
    print("summaries with a median of 3 or lower:", ", ".join(low) or "none")


if __name__ == "__main__":
    main()
