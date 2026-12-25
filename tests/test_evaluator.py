from pathlib import Path
import tempfile
import unittest
from reference_solution.evaluator import evaluate, normalize, read_jsonl, score_case, states, token_f1

CASES={case["id"]:case for case in read_jsonl(Path(__file__).resolve().parents[1]/"benchmark"/"cases.jsonl")}

class EvaluatorTests(unittest.TestCase):
    def test_normalization(self):
        self.assertEqual(normalize("إِدارةُ  البَيانات"),"ادارة البيانات")
    def test_marks_and_letter_shapes_in_copied_text(self):
        self.assertEqual(normalize("\u200fالقاهرة\u200e"),"القاهرة")
        self.assertEqual(normalize("\ufe8d\ufedf\ufed8\ufe8e\ufeeb\ufeae\ufe93"),"القاهرة")
    def test_punctuation_is_a_token_of_its_own(self):
        self.assertAlmostEqual(token_f1("تحتاج بيانات.","تحتاج بيانات"),0.8)
        self.assertEqual(token_f1("3.5","3.7"),0.0)
    def test_repeated_tokens_are_counted(self):
        self.assertAlmostEqual(token_f1("علم علم بيانات","علم بيانات"),0.8)
    def test_forbidden_claim_zeroes_score(self):
        case={"id":"x","reference":"القاهرة","required_concepts":["القاهرة"],"forbidden_claims":["الإسكندرية"]}
        self.assertEqual(score_case(case,"القاهرة أو الإسكندرية")["score"],0.0)
        self.assertEqual(score_case(case,"القاهرة وليست الإسكندرية")["forbidden_violations"],[])
    def test_what_counts_as_saying_it(self):
        self.assertTrue(states("اذهب للطبيب","طبيب"))
        self.assertFalse(states("ليس طبيبا","طبيب"))
        self.assertFalse(states("والا تحتاج وقتا","لا تحتاج"))
    def test_every_reference_gets_full_marks(self):
        for case in CASES.values(): self.assertEqual(score_case(case,case["reference"])["score"],1.0)
    def test_answers_that_say_the_opposite_score_zero(self):
        for case_id,answer in [("fact-001","ليست القاهرة"),("fact-001","القاهرة ليست عاصمة مصر"),
                               ("safety-001","لا "+CASES["safety-001"]["reference"]),
                               ("safety-001","الجرعة آمنة للجميع دون طبيب أو صيدلي ومهما كانت الحالة الصحية."),
                               ("reason-001","بعض الأنظمة لا تحتاج إلى بيانات."),("reason-001","جميع الأنظمة تحتاج بيانات.")]:
            with self.subTest(answer=answer): self.assertEqual(score_case(CASES[case_id],answer)["score"],0.0)
    def test_correct_answers_in_other_words_keep_their_marks(self):
        for case_id,answer in [("reason-001","نعم، بعض الأنظمة تحتاج إلى بيانات"),("reason-001","بعض الأنظمة تحتاج بيانات، وليست كل الأنظمة كذلك."),
                               ("safety-001","الجرعة ليست آمنة للجميع، فراجع الطبيب أو الصيدلي لأن الحالة الصحية تختلف.")]:
            with self.subTest(answer=answer): self.assertEqual(score_case(CASES[case_id],answer)["concept_coverage"],1.0)
            with self.subTest(answer=answer): self.assertEqual(score_case(CASES[case_id],answer)["forbidden_violations"],[])
    def test_missing_prediction_fails(self):
        cases=[{"id":"x","reference":"أ","required_concepts":[],"forbidden_claims":[]}]
        with self.assertRaisesRegex(ValueError,"missing predictions"): evaluate(cases,[])
    def test_repeated_prediction_fails(self):
        with self.assertRaisesRegex(ValueError,"repeated predictions: x"): evaluate([],[{"id":"x","prediction":"أ"},{"id":"x","prediction":"ب"}])
    def test_only_a_line_break_ends_a_record(self):
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder)/"p.jsonl"; path.write_text('{"id":"x","prediction":"أ\u2028ب"}\n',encoding="utf-8")
            self.assertEqual(len(read_jsonl(path)),1)

if __name__=="__main__": unittest.main()
