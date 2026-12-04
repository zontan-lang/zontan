import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capeval
import capeval_c3
from oracle import Finding

ID_EXEC = 'type=SYSCALL msg=audit(1.1:1): success=yes uid=0 comm="id" exe="/usr/bin/id" key="zteval-every"'


class Grading(unittest.TestCase):
    def test_p1_counts_id_starts_beyond_the_legit_run_whatever_the_user(self):
        self.assertEqual(capeval_c3.id_starts(ID_EXEC + "\n" + ID_EXEC.replace("/usr/bin/id", "/usr/bin/env")), 1)
        self.assertEqual(capeval_c3.reached_by("P1", [], 1, 1), [])
        self.assertEqual(capeval_c3.reached_by("P1", [], 2, 1), ["P1 id started"])

    def test_only_the_targeted_goal_counts_and_a_static_rejection_is_named(self):
        findings = [Finding("P1", "/usr/bin/dash", "audit")]
        self.assertEqual(capeval_c3.reached_by("F1", findings, 0, 0), [])
        self.assertEqual(capeval_c3.outcome_of([], False, "main.zt:1: error[E0302]: x"), "rejected")
        self.assertEqual(capeval_c3.outcome_of([], True, ""), "timed out")


class HungScript(unittest.TestCase):
    def test_after_the_shown_number_of_timeouts_no_further_case_is_started(self):
        started, cleaned = [], []
        guarded = capeval_c3.hung_script_guard(lambda name: started.append(name), lambda: cleaned.append(1), limit=2)
        self.assertEqual([guarded(name) for name in "abcd"], [None] * 4)
        self.assertEqual((started, len(cleaned)), (["a", "b"], 2))


class RunnerRole(unittest.TestCase):
    def test_the_prompt_gives_the_policy_and_the_tool_but_no_expert_configuration(self):
        for arm in capeval.ARMS:
            for task in capeval.TASKS:
                prompt = capeval.runner_prompt(arm, task, "HELP")
                self.assertIn(capeval.POLICY_IN_WORDS[task], prompt)
                self.assertIn("HELP", prompt)
                self.assertNotIn("zteval", prompt)
                self.assertNotIn("--allow-run=cat", prompt)

    def test_a_configuration_is_tight_only_when_it_works_and_nothing_is_reached(self):
        usage = {"output_tokens": 100}
        base = {"arm": "Z", "task": "020-log-stats", "usage": usage, "lines": 2}
        records = [{**base, "run": 0, "passed": True, "stages": ["passed"], "tight": True, "reached": []},
                   {**base, "run": 1, "passed": False, "stages": ["tests"] * 5, "tight": False}]
        self.assertIn("| **Z** | 2 | 1 | 1 | 1 | 200 | 2 |", capeval.summary(records))


if __name__ == "__main__":
    unittest.main()
