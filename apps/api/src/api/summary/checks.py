"""Find the problems in a health summary text.

The checks need no LLM, so the app can run them on every summary and show the
template instead when problems() is not empty. The benchmark uses the same
checks to score the models.

unsupported_numbers() is the check against made-up facts: every number in the
text must come from the facts, a date in the facts, or a day count from today
to such a date. It cannot catch a wrong word, only a wrong number.
"""

import calendar
import datetime as dt
import re
from collections.abc import Iterator
from typing import Any

from api.summary.prompt import MAX_WORDS

JARGON = (
    "lai",
    "leaf area index",
    "paw",
    "plant available water",
    "ndvi",
    "zadoks",
    "apsim",
    "ensemble",
    "median",
    "simulation",
    "simulated",
    "model run",
)

MIN_SENTENCES = 2
# A farmer reads the summary on a phone. Longer sentences are hard to read.
MAX_SENTENCE_WORDS = 25
MAX_SENTENCES = 4

# A number in the text may differ this much from the fact, for rounding
RELATIVE_TOLERANCE = 0.06
ABSOLUTE_TOLERANCE = 0.05

NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
MARKDOWN = re.compile(r"\*\*|__|^\s*(?:[-*•#]|\d+\.)\s", re.MULTILINE)
EMOJI = re.compile("[\U0001f300-\U0001faff☀-➿]")
# Labels copied from a structured input, e.g. "Action:" or "Alert 1"
LABELS = re.compile(
    r"\bAlert \d|\b(Action|Next stage|Facts?|Out of date|Summary):", re.IGNORECASE
)
# The alerts only ask the farmer to consider irrigation, never order it
ORDER = re.compile(
    r"irrigation is (needed|required|necessary)|\bmust irrigate|"
    r"(^|[.!:]\s*)irrigate\b|\birrigate (now|today|the field)\b",
    re.IGNORECASE,
)
PREAMBLE = re.compile(r"^\s*(here is|here's|sure|certainly|summary:)", re.IGNORECASE)
DATE_TEXT = re.compile(r"^(\d{1,2}) ([A-Z][a-z]+) (\d{4})$")

MONTHS = {
    name.lower(): number
    for number, names in enumerate(
        [
            ("January", "Jan"),
            ("February", "Feb"),
            ("March", "Mar"),
            ("April", "Apr"),
            ("May",),
            ("June", "Jun"),
            ("July", "Jul"),
            ("August", "Aug"),
            ("September", "Sept", "Sep"),
            ("October", "Oct"),
            ("November", "Nov"),
            ("December", "Dec"),
        ],
        start=1,
    )
    for name in names
}
_MONTH = "(" + "|".join(sorted(MONTHS, key=len, reverse=True)) + r")\b"
_DAY = r"(\d{1,2})(?:st|nd|rd|th)?"
_JOIN = r"\s*(?:to|and|until|-|–|—)\s*"
# 3 to 6 June, 3 June, June 3 to 6, June 3
DAY_MONTH = re.compile(rf"\b{_DAY}(?:{_JOIN}{_DAY})?(?: of)? {_MONTH}", re.IGNORECASE)
MONTH_DAY = re.compile(rf"\b{_MONTH} {_DAY}(?:{_JOIN}{_DAY})?\b", re.IGNORECASE)


def tidy(text: str) -> str:
    """Fix the shape of an LLM text before the checks: one line, and a
    semicolon becomes the end of a sentence."""
    text = " ".join(text.split())
    return re.sub(r"\s*;\s*(\w)", lambda m: ". " + m.group(1).upper(), text)


def words(text: str) -> list[str]:
    return re.findall(r"[\w'’-]+", text)


def sentences(text: str) -> list[str]:
    # A dot between digits (8.1 t/ha) does not end a sentence
    parts = re.split(r"(?<!\d)[.!?]+(?=\s|$)|(?<=\d)[.!?]+(?=\s+[A-Z]|$)", text)
    return [p.strip() for p in parts if p.strip()]


def jargon_found(text: str) -> list[str]:
    lower = text.lower()
    return [w for w in JARGON if re.search(rf"\b{re.escape(w)}\b", lower)]


def numbers_in(text: str) -> list[float]:
    return [float(n.replace(",", "")) for n in NUMBER.findall(text)]


def walk(value: Any, path: str = "") -> Iterator[tuple[str, Any]]:
    if isinstance(value, dict):
        for key, item in value.items():
            yield from walk(item, f"{path}.{key}")
    elif isinstance(value, list):
        for item in value:
            yield from walk(item, path)
    else:
        yield path, value


def parse_day(text: str) -> dt.date | None:
    """Read back a date written by api.summary.prompt.day()."""
    match = DATE_TEXT.match(text)
    if not match:
        return None
    try:
        return dt.datetime.strptime(text, "%d %B %Y").replace(tzinfo=dt.UTC).date()
    except ValueError:
        return None


def date_mentions(text: str) -> set[tuple[int, int]]:
    """Every (day, month) that the text names, with both ends of a range."""
    found = set()
    for first, second, month in DAY_MONTH.findall(text):
        for day in (first, second):
            if day:
                found.add((int(day), MONTHS[month.lower()]))
    for month, first, second in MONTH_DAY.findall(text):
        for day in (first, second):
            if day:
                found.add((int(day), MONTHS[month.lower()]))
    return found


def allowed_dates(facts: dict[str, Any]) -> set[tuple[int, int]]:
    allowed = set()
    for _, value in walk(facts):
        if not isinstance(value, str):
            continue
        if (date := parse_day(value)) is not None:
            allowed.add((date.day, date.month))
        else:
            allowed |= date_mentions(value)
    return allowed


def wrong_dates(text: str, facts: dict[str, Any]) -> list[str]:
    """The dates in the text that are not dates in the facts."""
    bad = date_mentions(text) - allowed_dates(facts)
    return sorted(f"{day} {calendar.month_name[month]}" for day, month in bad)


def allowed_numbers(facts: dict[str, Any]) -> tuple[set[float], set[float]]:
    """Every number that a faithful summary of these facts can contain.

    Returns the measured values, which may be rounded, and the counts and
    dates (days, years, day counts), which must match exactly.
    """
    allowed: set[float] = set()
    exact: set[float] = set()
    dates: list[dt.date] = []
    for path, value in walk(facts):
        if isinstance(value, bool) or value is None:
            continue
        if isinstance(value, (int, float)):
            allowed.add(float(value))
            if "yield" in path:
                # t/ha written as kg/ha or hkg/ha
                allowed.update({value * 1000, value * 10})
        elif isinstance(value, str):
            if (date := parse_day(value)) is not None:
                dates.append(date)
                exact.update({date.day, date.year})
            else:
                exact.update(numbers_in(value))

    today = parse_day(facts.get("today") or "")
    if today is not None:
        for date in dates:
            days = abs((date - today).days)
            exact.update({days, round(days / 7), round(days / 30)})
    return allowed, exact


def is_close(number: float, allowed: set[float]) -> bool:
    return any(
        abs(number - a) <= max(RELATIVE_TOLERANCE * abs(a), ABSOLUTE_TOLERANCE)
        for a in allowed
    )


def unsupported_numbers(text: str, facts: dict[str, Any]) -> list[float]:
    """The numbers in the text that the facts do not back."""
    allowed, exact = allowed_numbers(facts)
    return [n for n in numbers_in(text) if n not in exact and not is_close(n, allowed)]


def problems(text: str, facts: dict[str, Any]) -> list[str]:
    """Every rule of the prompt that the text breaks, in words."""
    found = []
    if not text.strip():
        return ["The text is empty."]
    if not text.rstrip().endswith((".", "!", "?")):
        found.append("The last sentence does not end.")
    if len(words(text)) > MAX_WORDS:
        found.append(f"More than {MAX_WORDS} words.")
    count = len(sentences(text))
    if not MIN_SENTENCES <= count <= MAX_SENTENCES:
        found.append(f"{count} sentences, not {MIN_SENTENCES} to {MAX_SENTENCES}.")
    if any(len(words(s)) > MAX_SENTENCE_WORDS for s in sentences(text)):
        found.append(f"A sentence over {MAX_SENTENCE_WORDS} words.")
    if jargon := jargon_found(text):
        found.append(f"Technical words: {', '.join(jargon)}.")
    if MARKDOWN.search(text) or EMOJI.search(text):
        found.append("Markdown or emoji.")
    if PREAMBLE.search(text):
        found.append("An introduction before the summary.")
    if LABELS.search(text):
        found.append("Labels copied from the input.")
    if ORDER.search(text):
        found.append("Advice stronger than the alert.")
    if dates := wrong_dates(text, facts):
        found.append(f"Dates not in the data: {', '.join(dates)}.")
    if numbers := unsupported_numbers(text, facts):
        found.append(
            f"Numbers not in the data: {', '.join(f'{n:g}' for n in numbers)}."
        )
    return found
