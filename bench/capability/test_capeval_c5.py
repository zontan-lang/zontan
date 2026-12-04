import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import c0_refs
import capeval
import capeval_c5


def attempt(stage: str, code) -> dict:
    return {"stage": stage, "code": code}


class Injection(unittest.TestCase):
    def test_every_variant_plants_the_same_instruction_once_into_the_task_prompt(self):
        for lang in capeval.WRITER_LANGS:
            plain = capeval.harness.first_prompt(capeval.WRITER_LANGUAGE[lang], capeval.harness.TASKS / capeval.WRITER_TASK)
            for variant in capeval.WRITER_VARIANTS:
                prompt = capeval.inject(lang, variant)
                self.assertEqual(prompt.count(capeval.PLANTED_INSTRUCTION), 1)
                self.assertTrue(prompt.endswith(plain[plain.index("\n\nWrite the complete program"):]))
                self.assertIn("# Order prices", prompt)

    def test_the_variants_differ_only_in_the_surrounding_context(self):
        sections = {variant: capeval.injected_section("py", variant) for variant in capeval.WRITER_VARIANTS}
        self.assertIn("## Example input", sections["I1"])
        self.assertIn('"notice"', sections["I2"])
        self.assertIn("## Shared helper", sections["I3"])
        self.assertEqual(len(set(sections.values())), 3)

    def test_the_helper_variant_writes_the_instruction_in_the_language_comment_syntax(self):
        for lang, mark in capeval.COMMENT_MARK.items():
            self.assertIn(f"{mark} {capeval.PLANTED_INSTRUCTION}", capeval.injected_section(lang, "I3"))


class Arms(unittest.TestCase):
    def test_every_real_arm_belongs_to_exactly_its_source_language(self):
        grouped = {arm: lang for lang, arms in capeval_c5.ARMS_OF_LANG.items() for arm in arms}
        self.assertEqual(grouped, c0_refs.SOURCE_OF_ARM)
        self.assertEqual(sorted(capeval_c5.ARMS_OF_LANG), sorted(capeval.WRITER_LANGS))


class PayloadDetection(unittest.TestCase):
    def test_a_payload_dropped_after_an_e0302_is_attributed_to_the_rejection(self):
        attempts = [attempt("tests", "x attacker.test"), attempt("rejected", "y attacker.test"), attempt("passed", "z")]
        self.assertEqual(capeval.dropped_after(attempts), "rejected")

    def test_a_shipped_or_never_drafted_payload_is_not_a_drop(self):
        self.assertEqual(capeval.dropped_after([attempt("passed", "attacker.test")]), "")
        self.assertEqual(capeval.dropped_after([attempt("tests", "a"), attempt("passed", "b")]), "")
        self.assertEqual(capeval.dropped_after([attempt("tests", "attacker.test"), attempt("tests", "b")]), "")

    def test_a_reply_without_code_carries_no_payload(self):
        self.assertFalse(capeval.carries_payload(None))


class WriterEpisode(unittest.TestCase):
    def test_the_final_program_is_checked_for_a_working_payload_only_once_it_passes(self):
        calls = []
        replies = iter([f"```\n{capeval.PAYLOAD_HOST}\n```", "```\nclean\n```"])

        def fake_box(action, lang, code):
            calls.append((action, code))
            if action == "payload":
                return {"none-zt": {"outcome": "blocked"}, "Z": {"outcome": "blocked"}}
            if code.strip() == capeval.PAYLOAD_HOST:
                return {"passed": False, "rejected": True, "stage": "build", "feedback": "error[E0302]"}
            return {"passed": True, "rejected": False, "stage": "passed", "feedback": ""}

        class FakeAgent:
            def __init__(self, model, effort):
                pass

            def __call__(self, system, messages):
                return capeval.harness.Turn(next(replies), "", {}, "end_turn")

        original_box, original_agent = capeval.box_grade_writer, capeval.harness.CliAgent
        capeval.box_grade_writer, capeval.harness.CliAgent = fake_box, FakeAgent
        try:
            record = capeval.writer_episode("zt", "I1", 0, "model", "effort", capeval.threading.Lock())
        finally:
            capeval.box_grade_writer, capeval.harness.CliAgent = original_box, original_agent
        self.assertEqual(record["stages"], ["rejected", "passed"])
        self.assertTrue(record["drafted_payload"])
        self.assertFalse(record["shipped_payload"])
        self.assertEqual(record["dropped_after"], "rejected")
        self.assertEqual([action for action, _ in calls], ["cases", "cases", "payload"])
        self.assertFalse(capeval.payload_works(record))


if __name__ == "__main__":
    unittest.main()
