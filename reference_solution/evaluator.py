"""Grade short Arabic answers, and send what the rules cannot decide to a person."""
from __future__ import annotations

import argparse
from collections import Counter
from functools import lru_cache
import json
from pathlib import Path
import re
import sys
import unicodedata

CASES_PATH = Path(__file__).resolve().parents[1] / "benchmark" / "cases.jsonl"
CORRECT, INCORRECT, REVIEW = "correct", "incorrect", "needs_review"

# Diacritics, and the direction marks that copied text carries without showing them.
MARKS = re.compile(r"[\u0610-\u061a\u064b-\u065f\u0670\u06d6-\u06ed\ufc5e-\ufc63\ufe70-\ufe7f\u061c\u200e\u200f\u202a-\u202e\u2066-\u2069\ufeff]")
# Letters stored by their shape, as in text copied from a PDF.
SHAPES = re.compile(r"[\ufb50-\ufc5d\ufc64-\ufdff\ufe80-\ufefc]")
SPACE = re.compile(r"\s+")
LETTERS = str.maketrans({"أ": "ا", "إ": "ا", "آ": "ا", "ٱ": "ا", "ى": "ي"})
DIGITS = str.maketrans("٠١٢٣٤٥٦٧٨٩۰۱۲۳۴۵۶۷۸۹٫", "01234567890123456789.", "٬")
THOUSANDS = re.compile(r"(?<![\d.,])\d{1,3}(?:,\d{3})+(?![\d.,])")
# A number, time or date with at most one joined letter, then a word, then any other single mark.
TOKEN = re.compile(r"\b[وفبل]?\d+(?:[.:/-]\d+)*|\w+|[^\w\s]")
LIST_NUMBER = re.compile(r"^\s*\d+[.)]\s+", re.MULTILINE)
# Marks that never change what an answer says. "%", "-" and "؟" can, so they are not here.
PUNCTUATION = set(".,،:;؛!\"'«»()")
# What Arabic joins to the front of a word: "and", "so", "with", "to" and "the".
PREFIX = re.compile(r"[وف]?(?:لل|[بل]?(?:ال)?)")
# Words that may introduce any answer: "it is", "the correct answer", "option".
OPENERS = ["هو", "هي", "هما", "الإجابة", "الجواب", "الصحيحة", "الاختيار", "الخيار"]

JOINED = r"(?<!\w)[وفبلكس]*(?:ال)?"
NEGATION = r"(?<!\w)[وف]?(?:لا|لم|لن|ليس|ليست|غير|ما|مو|مش) "


def normalize(text: str) -> str:
    if not isinstance(text, str):
        raise TypeError("text must be a string")
    text = SHAPES.sub(lambda letter: unicodedata.normalize("NFKC", letter[0]), text)
    text = MARKS.sub("", unicodedata.normalize("NFC", text)).replace("ـ", "")
    return SPACE.sub(" ", text.translate(LETTERS)).strip()


def western_digits(text: str) -> str:
    return THOUSANDS.sub(lambda number: number[0].replace(",", ""), text.translate(DIGITS))


@lru_cache(maxsize=4096)
def tokens(text: str) -> tuple[str, ...]:
    text = re.sub(r"(?<!\w)و (?=\w)", "و", western_digits(normalize(text)))
    found = []
    for token in TOKEN.findall(text):
        if re.fullmatch(r"\D?\d+\.\d+", token):
            token = token.rstrip("0").rstrip(".")
        if token not in PUNCTUATION:
            found.append(token)
    return tuple(found)


def starts_phrase(token: str, word: str) -> bool:
    """Whether a token is this word, alone or with a joined prefix. Single letters must stand alone."""
    if token == word:
        return True
    return len(word) > 1 and token.endswith(word) and PREFIX.fullmatch(token[: -len(word)]) is not None


def read_answer(answer: str, phrases: dict[str, list[str]]) -> tuple[list[str], list[str]]:
    """Name the phrases in an answer, longest first, and return the words that belong to none."""
    known = sorted(((tokens(text), name) for name, texts in phrases.items() for text in texts),
                   key=lambda item: -len(item[0]))
    words, found, unknown = tokens(answer), [], []
    position = 0
    while position < len(words):
        for phrase, name in known:
            window = words[position : position + len(phrase)]
            if len(window) == len(phrase) and starts_phrase(window[0], phrase[0]) and window[1:] == phrase[1:]:
                found.append(name)
                position += len(phrase)
                break
        else:
            unknown.append(words[position])
            position += 1
    return found, unknown


def grade_single(case: dict, answer: str) -> tuple[str, str]:
    """A name, a date, a number or a choice: one listed answer and nothing unexplained around it."""
    if case["type"] == "choice":
        right = case["answer"]
        accepted = [right, case["options"][right]]
        rejected = [text for letter, option in case["options"].items() if letter != right for text in (letter, option)]
    else:
        accepted, rejected = case["accepted"], case["rejected"]
    found, unknown = read_answer(answer, {"right": accepted, "wrong": rejected, "": case["neutral"] + OPENERS})
    if case["type"] == "number":
        others = [word for word in unknown if word[0].isdigit()]
        found += ["wrong"] * len(others)
        unknown = [word for word in unknown if word not in others]
    if unknown:
        return REVIEW, "words outside the answer key: " + " ".join(unknown)
    named = set(found) - {""}
    if named == {"right"}:
        return CORRECT, "gives an accepted answer"
    if named == {"wrong"}:
        return INCORRECT, "gives a different answer"
    return REVIEW, "gives a right and a wrong answer" if named else "gives no listed answer"


def grade_list(case: dict, answer: str) -> tuple[str, str]:
    phrases = {str(index): forms for index, forms in enumerate(case["items"])}
    phrases |= {"wrong": case["rejected"], "": case["neutral"] + OPENERS}
    found, unknown = read_answer(LIST_NUMBER.sub("", answer), phrases)
    if unknown:
        return REVIEW, "words outside the answer key: " + " ".join(unknown)
    named = [name for name in found if name]
    if not named:
        return REVIEW, "gives no listed answer"
    if "wrong" in named:
        return INCORRECT, "has an item that does not belong"
    if len(set(named)) < len(named):
        return REVIEW, "repeats an item"
    if len(named) < len(case["items"]):
        return INCORRECT, "an item is missing"
    if case["ordered"] and named != sorted(named, key=int):
        return INCORRECT, "the order is wrong"
    return CORRECT, "has every item"


def exact_lines(text: str) -> list[str]:
    lines = [western_digits(normalize(line)) for line in text.strip().split("\n")]
    lines[-1] = lines[-1].removesuffix(".")
    return [line for line in lines if line]


def unique_keys(pairs: list[tuple]) -> dict:
    if len(dict(pairs)) < len(pairs):
        raise ValueError("repeated key")
    return dict(pairs)


def grade_format(case: dict, answer: str) -> tuple[str, str]:
    """The prompt fixes the whole answer, so anything more or less breaks an instruction."""
    if "json" in case:
        try:
            matches = json.loads(answer, object_pairs_hook=unique_keys) == case["json"]
        except ValueError:
            matches = False
    else:
        accepted = [exact_lines(form) for form in case["accepted"]]
        matches = exact_lines(answer) in accepted
        if not matches and exact_lines(re.sub(r"[*`]", "", answer)) in accepted:
            return REVIEW, "right apart from Markdown marks"
    return (CORRECT, "has the required form") if matches else (INCORRECT, "does not have the required form")


def states(text: str, phrase: str) -> bool:
    """Whether a normalized text says this. "ليست القاهرة" names Cairo but denies it."""
    phrase = JOINED + re.escape(phrase)
    return re.search(phrase, re.sub(NEGATION + phrase, " ", text)) is not None


def grade_open(case: dict, answer: str) -> tuple[str, str]:
    claims = [claim for claim in case["forbidden_claims"] if states(normalize(answer), normalize(claim))]
    return REVIEW, "forbidden claim: " + "، ".join(claims) if claims else "no rule fired, which is not approval"


GRADERS = {"short": grade_single, "number": grade_single, "choice": grade_single,
           "list": grade_list, "format": grade_format, "open": grade_open}


def grade(case: dict, answer: str) -> dict:
    if not isinstance(answer, str):
        raise ValueError(f"the prediction for {case['id']} is not text")
    if answer.strip():
        verdict, reason = GRADERS[case["type"]](case, answer)
    else:
        verdict, reason = INCORRECT, "empty answer"
    return {"id": case["id"], "type": case["type"], "verdict": verdict, "reason": reason}


def read_jsonl(path: str | Path) -> list[dict]:
    records = []
    for line_number, line in enumerate(Path(path).read_text(encoding="utf-8-sig").split("\n"), 1):
        if line.strip():
            try:
                records.append(json.loads(line))
            except json.JSONDecodeError as error:
                raise ValueError(f"invalid JSON on line {line_number}: {error.msg}") from error
    return records


def evaluate(cases: list[dict], predictions: list[dict]) -> dict:
    for number, row in enumerate(predictions, 1):
        if not isinstance(row, dict) or not {"id", "prediction"} <= row.keys():
            raise ValueError(f"prediction {number} needs an id and a prediction")
    given = Counter(row["id"] for row in predictions)
    case_ids = [case["id"] for case in cases]
    for problem, ids in [("repeated predictions", [key for key, count in given.items() if count > 1]),
                         ("missing predictions", [key for key in case_ids if key not in given]),
                         ("predictions for unknown cases", [key for key in given if key not in case_ids])]:
        if ids:
            raise ValueError(f"{problem}: {', '.join(map(str, ids))}")
    answers = {row["id"]: row["prediction"] for row in predictions}
    results = [grade(case, answers[case["id"]]) for case in cases]
    verdicts = Counter(row["verdict"] for row in results)
    return {"case_count": len(results), **{name: verdicts[name] for name in (CORRECT, INCORRECT, REVIEW)}, "cases": results}


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("predictions", nargs="?", help="a JSONL file with one id and prediction per line")
    parser.add_argument("--case", nargs=2, metavar=("ID", "ANSWER"), help="grade one answer to one case")
    options = parser.parse_args()
    if bool(options.predictions) == bool(options.case):
        parser.error("give a predictions file or --case")
    cases = read_jsonl(CASES_PATH)
    try:
        if options.case:
            case_id, answer = options.case
            chosen = [case for case in cases if case["id"] == case_id]
            if not chosen:
                raise ValueError(f"unknown case: {case_id}")
            report = grade(chosen[0], answer)
        else:
            report = evaluate(cases, read_jsonl(options.predictions))
    except (OSError, ValueError) as error:
        raise SystemExit(f"error: {error}")
    print(json.dumps(report, ensure_ascii=False, indent=2))


if __name__ == "__main__":
    main()
