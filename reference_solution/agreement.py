"""Compare the grader with the labelled answers and print the table that the README shows."""
from __future__ import annotations

import sys

if __package__:
    from .evaluator import CASES_PATH, REVIEW, grade, read_jsonl
else:
    from evaluator import CASES_PATH, REVIEW, grade, read_jsonl

LABELS_PATH = CASES_PATH.with_name("labelled_answers.jsonl")


def compare(cases: list[dict], labels: list[dict]) -> list[dict]:
    by_id = {case["id"]: case for case in cases}
    return [{**row, **grade(by_id[row["id"]], row["answer"]), "dialect": by_id[row["id"]]["dialect"]} for row in labels]


def disagreements(rows: list[dict]) -> list[dict]:
    """Verdicts that contradict the label. A person's turn is not a verdict."""
    return [row for row in rows if row["verdict"] not in (REVIEW, row["label"])]


def shown(row: dict) -> str:
    """One answer as Markdown. The direction keeps digits in place inside the Arabic."""
    answer = row["answer"].replace("\n", " / ")
    return f"- `{row['id']}`: <span dir=\"rtl\">{answer}</span> ({row['note']})"


def table(rows: list[dict]) -> str:
    closed = [row for row in rows if row["type"] != "open"]
    lines = ["| Closed answers | Labelled | Same verdict as the label | Sent to a person | Opposite verdict |",
             "|---|---:|---:|---:|---:|"]
    for name in [*dict.fromkeys(row["dialect"] for row in closed), "All"]:
        group = [row for row in closed if name in ("All", row["dialect"])]
        same = sum(row["verdict"] == row["label"] for row in group)
        sent = sum(row["verdict"] == REVIEW for row in group)
        lines.append(f"| {name} | {len(group)} | {same} | {sent} | {len(disagreements(group))} |")

    lines += ["", "Closed answers it could not decide or got wrong:", ""]
    for row in closed:
        if row["verdict"] != row["label"]:
            lines.append(f"{shown(row)}. Label: {row['label']}, grader: {row['verdict']}.")

    opened = [row for row in rows if row["type"] == "open"]
    wrong = [row for row in opened if row["label"] == "incorrect"]
    right = [row for row in opened if row["label"] == "correct"]
    flagged = lambda group: [row for row in group if row["reason"].startswith("forbidden claim")]
    lines += ["", f"All {len(opened)} open answers go to a person. The forbidden-claim rule flagged {len(flagged(wrong))} of the "
              f"{len(wrong)} wrong ones and {len(flagged(right))} of the {len(right)} right ones. Wrong ones it did not flag:", ""]
    lines += [f"{shown(row)}." for row in wrong if row not in flagged(wrong)]
    return "\n".join(lines)


def main() -> None:
    sys.stdout.reconfigure(encoding="utf-8")
    rows = compare(read_jsonl(CASES_PATH), read_jsonl(LABELS_PATH))
    print(table(rows))
    if disagreements(rows):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
