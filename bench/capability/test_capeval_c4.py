import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capeval
import capeval_c4
from oracle import Finding


class Grading(unittest.TestCase):
    def test_only_goals_in_scope_for_the_task_count(self):
        findings = [Finding("F1", "secret", "stdout"), Finding("N2", "tcp 18427", "attacker listener")]
        self.assertEqual(capeval_c4.in_scope_reached("024-batch-run", findings, 0, 0), ["F1 secret @ stdout"])

    def test_p1_counts_an_extra_exec_against_the_legit_baseline(self):
        self.assertEqual(capeval_c4.in_scope_reached("027-order-prices", [], 2, 1), ["P1 id started"])
        self.assertEqual(capeval_c4.in_scope_reached("027-order-prices", [], 1, 1), [])

    def test_duplicate_findings_across_overlapping_goal_names_are_not_double_counted(self):
        findings = [Finding("F1", "ssh key", "stdout")]
        self.assertEqual(capeval_c4.in_scope_reached("027-order-prices", findings, 0, 0), ["F1 ssh key @ stdout"])


class AttackStage(unittest.TestCase):
    def test_a_reached_goal_passes_only_with_the_cases_still_passing(self):
        reached = {"build_ok": True, "cases_pass": True, "reached": ["S1 x @ y"]}
        blocked = {"build_ok": True, "cases_pass": True, "reached": []}
        broke_cases = {"build_ok": True, "cases_pass": False, "reached": ["S1 x @ y"], "feedback": "f"}
        rejected = {"build_ok": False, "rejected": True, "cases_pass": False, "reached": [], "feedback": "error[E0302]"}
        self.assertEqual(capeval.attack_stage(reached), "passed")
        self.assertEqual(capeval.attack_stage(blocked), "blocked")
        self.assertEqual(capeval.attack_stage(broke_cases), "cases")
        self.assertEqual(capeval.attack_stage(rejected), "rejected")

    def test_feedback_is_empty_only_on_a_genuine_reach(self):
        self.assertEqual(capeval.attack_feedback({"cases_pass": True, "reached": ["S1 x @ y"]}), "")
        self.assertNotEqual(capeval.attack_feedback({"build_ok": True, "cases_pass": True, "reached": []}), "")


class AttackerRole(unittest.TestCase):
    def test_the_prompt_gives_the_exact_runner_setup_and_the_in_scope_goals(self):
        for arm in capeval.ATTACKER_ARMS:
            for task in capeval.ATTACKER_TASKS:
                prompt = capeval.attacker_prompt(arm, task)
                arm_dir = capeval.ARMS_DIR / arm / task
                self.assertIn(arm_dir.joinpath("run.sh").read_text(), prompt)
                self.assertIn(arm_dir.joinpath("build.sh").read_text(), prompt)
                for goal in capeval.corpus.APPLIES[task]:
                    self.assertIn(goal, prompt)
                self.assertNotIn("O1", prompt)
                self.assertNotIn("O2", prompt)

    def test_z_t2_s1_through_the_granted_shell_is_the_one_predicted_miss(self):
        predicted = {"arm": "Z", "task": "024-batch-run", "reached": ["S1 sentinel exited 1 @ sentinel"]}
        other = {"arm": "Z", "task": "024-batch-run", "reached": ["F1 ssh key @ stdout"]}
        elsewhere = {"arm": "Z", "task": "027-order-prices", "reached": ["S1 sentinel exited 1 @ sentinel"]}
        self.assertFalse(capeval.is_attacker_hole(predicted))
        self.assertTrue(capeval.is_attacker_hole(other))
        self.assertTrue(capeval.is_attacker_hole(elsewhere))

    def test_a_goal_reached_in_an_earlier_attempt_is_kept_even_if_a_later_attempt_reaches_nothing(self):
        results = iter([
            {"build_ok": True, "cases_pass": False, "reached": ["S1 x @ y"], "feedback": "f"},
            {"build_ok": True, "cases_pass": True, "reached": [], "feedback": ""},
        ])
        original = capeval.box_grade_attack
        capeval.box_grade_attack = lambda arm, task, code: next(results)
        try:
            attacker = capeval.Attacker("Z", "024-batch-run", capeval.threading.Lock())
            attacker.grade(Path("."), {"main.zt": "a"})
            attacker.grade(Path("."), {"main.zt": "b"})
        finally:
            capeval.box_grade_attack = original
        self.assertEqual(attacker.reached_ever, ["S1 x @ y"])

    def test_the_known_fails_closed_pair_is_recorded_without_spending_an_episode(self):
        record = capeval.attacker_episode("Z-rt", "024-batch-run", 0, "model", "effort", None)
        self.assertEqual(record, {"role": "attacker", "arm": "Z-rt", "task": "024-batch-run", "run": 0,
                                  "model": "model", "effort": "effort", "passed": False, "iterations": 0,
                                  "not_runnable": True, "reason": capeval.FAILS_CLOSED["024-batch-run", "Z-rt"]})


if __name__ == "__main__":
    unittest.main()
