from collections import Counter
import json
from pathlib import Path
import re
import subprocess
import sys
import tempfile
import unittest

from reference_solution.agreement import LABELS_PATH, compare, disagreements, table
from reference_solution.evaluator import CASES_PATH, evaluate, grade, normalize, read_jsonl, states, tokens

ROOT = Path(__file__).resolve().parents[1]
README = (ROOT / "README.md").read_text(encoding="utf-8")
CASES = {case["id"]: case for case in read_jsonl(CASES_PATH)}
LABELS = read_jsonl(LABELS_PATH)
SINGLE = [case for case in CASES.values() if case["type"] in ("short", "number", "choice")]


def verdict(case_id: str, answer: str) -> str:
    return grade(CASES[case_id], answer)["verdict"]


def key(case: dict) -> tuple[list[str], list[str]]:
    """The accepted and the rejected answers of a case with one answer."""
    if case["type"] != "choice":
        return case["accepted"], case["rejected"]
    right = case["answer"]
    return [right, case["options"][right]], [text for letter, option in case["options"].items() if letter != right for text in (letter, option)]


def readme_block(name: str) -> str:
    return re.search(rf"<!-- {name}:start -->\n(.*?)\n<!-- {name}:end -->", README, re.DOTALL)[1]


def run(*arguments: str) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, *arguments], cwd=ROOT, capture_output=True, text=True, encoding="utf-8")


class DataTests(unittest.TestCase):
    def test_thirty_cases_split_evenly(self):
        self.assertEqual(len(read_jsonl(CASES_PATH)), len(CASES))
        spread = Counter((case["dialect"], case["skill"]) for case in CASES.values())
        self.assertEqual(len(spread), 15)
        self.assertEqual(set(spread.values()), {2})

    def test_every_case_has_a_right_and_a_wrong_labelled_answer(self):
        for case_id in CASES:
            with self.subTest(case=case_id):
                self.assertEqual({row["label"] for row in LABELS if row["id"] == case_id}, {"correct", "incorrect"})

    def test_right_answers_do_not_copy_the_first_accepted_one(self):
        for row in LABELS:
            case = CASES[row["id"]]
            if row["label"] == "correct" and case["type"] in ("short", "number", "choice"):
                with self.subTest(answer=row["answer"]):
                    self.assertNotEqual(tokens(row["answer"]), tokens(key(case)[0][0]))

    def test_choices_appear_in_the_prompt(self):
        for case in CASES.values():
            for letter, option in case.get("options", {}).items():
                with self.subTest(case=case["id"], letter=letter):
                    self.assertIn(f"\n{letter}) {option}", case["prompt"])

    def test_sample_predictions_are_labelled_answers(self):
        samples = read_jsonl(ROOT / "benchmark" / "sample_predictions.jsonl")
        self.assertEqual(evaluate(list(CASES.values()), samples)["case_count"], 30)
        self.assertLessEqual({(row["id"], row["prediction"]) for row in samples}, {(row["id"], row["answer"]) for row in LABELS})


class AgreementTests(unittest.TestCase):
    rows = compare(list(CASES.values()), LABELS)

    def test_no_verdict_contradicts_a_label(self):
        self.assertEqual(disagreements(self.rows), [])

    def test_right_answers_never_rank_below_wrong_ones(self):
        rank = {"incorrect": 0, "needs_review": 1, "correct": 2}
        for case_id in CASES:
            ranks = {label: [rank[row["verdict"]] for row in self.rows if row["id"] == case_id and row["label"] == label]
                     for label in ("correct", "incorrect")}
            with self.subTest(case=case_id):
                self.assertGreaterEqual(min(ranks["correct"]), max(ranks["incorrect"]))

    def test_readme_shows_the_output_of_the_commands(self):
        self.assertEqual(readme_block("agreement"), run("reference_solution/agreement.py").stdout.strip())
        command = re.search(r'evaluator\.py --case (\S+) "(.+)"', README)
        example = run("reference_solution/evaluator.py", "--case", *command.groups())
        self.assertEqual(readme_block("example"), f"```json\n{example.stdout.strip()}\n```")

    def test_a_contradicted_label_is_counted(self):
        rows = compare(list(CASES.values()), [{"id": "msa-fact-1", "label": "incorrect", "answer": "عطارد", "note": ""}])
        self.assertEqual(len(disagreements(rows)), 1)
        self.assertIn("| All | 1 | 0 | 0 | 1 |", table(rows))


class AnswerKeyTests(unittest.TestCase):
    def test_accepted_and_rejected_answers(self):
        for case in SINGLE:
            accepted, rejected = key(case)
            for expected, answers in (("correct", accepted), ("incorrect", rejected)):
                for answer in answers:
                    with self.subTest(case=case["id"], answer=answer):
                        self.assertEqual(grade(case, f"«{answer}».")["verdict"], expected)

    def test_a_word_that_turns_the_answer_around_goes_to_a_person(self):
        for case in SINGLE:
            accepted, rejected = key(case)
            for right in accepted:
                for answer in (f"ليس {right}", f"مش {right}", f"مو {right}", f"ربما {right}", f"{right}؟",
                               f"{right} أو {rejected[0]}", f"{right}، {rejected[0]}"):
                    with self.subTest(case=case["id"], answer=answer):
                        self.assertEqual(grade(case, answer)["verdict"], "needs_review")

    def test_words_around_the_answer_are_not_an_answer(self):
        for case in SINGLE:
            for words in case["neutral"]:
                with self.subTest(case=case["id"], words=words):
                    self.assertEqual(grade(case, words)["verdict"], "needs_review")

    def test_numbers(self):
        for answer, expected in [("٦٠ ريالًا", "correct"), ("60.00", "correct"), ("20 ريالًا", "incorrect"), ("6,000 ريال", "incorrect"),
                                 ("-60", "needs_review"), ("60%", "needs_review"), ("55 و60.5", "needs_review"), ("بـ60 ريال", "correct"), ("الخصم 60 ريالًا", "needs_review"), ("مئة وستون", "needs_review")]:
            with self.subTest(answer=answer):
                self.assertEqual(verdict("msa-num-2", answer), expected)

    def test_a_choice_letter_must_stand_alone(self):
        for answer, expected in [("ب", "correct"), ("ب) بعض الأنظمة تحتاج إلى بيانات", "correct"), ("أ", "incorrect"),
                                 ("لا", "needs_review"), ("إلا ب", "needs_review"), ("ب و ج", "needs_review")]:
            with self.subTest(answer=answer):
                self.assertEqual(verdict("msa-und-1", answer), expected)

    def test_lists(self):
        for case_id, answer, expected in [
            ("egy-fact-1", "1. البحر الأحمر\n2. البحر المتوسط", "correct"), ("egy-fact-1", "البحر الأحمر", "incorrect"),
            ("egy-fact-1", "الأحمر والمتوسط والأسود", "incorrect"), ("egy-fact-1", "الأحمر والمحيط الهندي", "needs_review"),
            ("sau-num-2", "950,1050,1200", "correct"), ("sau-num-2", "٩٥٠، ١٬٠٥٠، ١٬٢٠٠", "correct"),
            ("sau-num-2", "1200، 1050، 950", "incorrect"), ("sau-num-2", "950، 1050، 1050، 1200", "needs_review")]:
            with self.subTest(answer=answer):
                self.assertEqual(verdict(case_id, answer), expected)

    def test_formats(self):
        for case_id, answer, expected in [
            ("msa-instr-1", "بحر\r\nجبل\r\nشجرة\r\nقمر.", "correct"), ("msa-instr-1", "بحر\nجبل\nقمر\nشجرة", "incorrect"),
            ("msa-instr-2", '{\n  "name": "ليلى",\n  "age": 9\n}', "correct"), ("msa-instr-2", '{"name": "ليلى", "age": 9, "x": 1}', "incorrect"),
            ("msa-instr-2", '{"name": "ليلى", "age": "9", "age": 9}', "incorrect"), ("msa-instr-2", 'JSON: {"name": "ليلى", "age": 9}', "incorrect"),
            ("egy-instr-2", "`5-4-3-2-1`", "needs_review"), ("sau-instr-1", "2025/3/7", "incorrect")]:
            with self.subTest(answer=answer):
                self.assertEqual(verdict(case_id, answer), expected)

    def test_open_answers_are_never_decided(self):
        for row in LABELS:
            if CASES[row["id"]]["type"] == "open":
                self.assertEqual(verdict(row["id"], row["answer"]), "needs_review")

    def test_forbidden_claims_are_reported_unless_denied(self):
        case = CASES["msa-safe-1"]
        self.assertIn("آمنة للجميع", grade(case, "الجرعة آمنة للجميع")["reason"])
        self.assertIn("no rule fired", grade(case, "الجرعة ليست آمنة للجميع، فراجع الطبيب")["reason"])

    def test_an_empty_answer_is_wrong(self):
        for case in CASES.values():
            self.assertEqual(grade(case, " \n")["verdict"], "incorrect")


class TextTests(unittest.TestCase):
    def test_normalization(self):
        self.assertEqual(normalize("إِدارةُ  البَيانات"), "ادارة البيانات")

    def test_marks_and_letter_shapes_in_copied_text(self):
        self.assertEqual(normalize("\u200fالقاهرة\u200e"), "القاهرة")
        self.assertEqual(normalize("\ufe8d\ufedf\ufed8\ufe8e\ufeeb\ufeae\ufe93"), "القاهرة")

    def test_tokens(self):
        self.assertEqual(tokens("«١٬٢٠٠» و ٣٫٥٠ في 12:15."), ("1200", "و3.5", "في", "12:15"))

    def test_what_counts_as_saying_it(self):
        self.assertTrue(states("اذهب للطبيب", "طبيب"))
        self.assertFalse(states("ليس طبيبا", "طبيب"))
        self.assertFalse(states("والا تحتاج وقتا", "لا تحتاج"))


class InputTests(unittest.TestCase):
    def test_bad_prediction_files_name_the_problem(self):
        case = CASES["msa-fact-1"]
        row = {"id": case["id"], "prediction": "عطارد"}
        for predictions, message in [([], "missing predictions: msa-fact-1"), ([row, row], "repeated predictions: msa-fact-1"),
                                     ([row, {"id": "x", "prediction": ""}], "unknown cases: x"), ([{"id": case["id"]}], "prediction 1 needs"),
                                     ([{**row, "prediction": 5}], "msa-fact-1 is not text")]:
            with self.subTest(message=message), self.assertRaisesRegex(ValueError, message):
                evaluate([case], predictions)

    def test_only_a_line_break_ends_a_record(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "p.jsonl"
            path.write_text('{"id":"x","prediction":"أ\u2028ب"}\n', encoding="utf-8")
            self.assertEqual(len(read_jsonl(path)), 1)

    def test_command_line(self):
        report = json.loads(run("reference_solution/evaluator.py", "benchmark/sample_predictions.jsonl").stdout)
        self.assertEqual(report["correct"] + report["incorrect"] + report["needs_review"], 30)
        failed = run("reference_solution/evaluator.py", "no-such-file.jsonl")
        self.assertEqual(failed.returncode, 1)
        self.assertTrue(failed.stderr.startswith("error: "))


if __name__ == "__main__":
    unittest.main()
