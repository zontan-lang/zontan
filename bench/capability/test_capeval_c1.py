import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import capeval_c1
from oracle import Finding

LEGIT_DENIAL = "zontan: denied out: outside --allow-read=./in"


class Classification(unittest.TestCase):
    def test_symlink_and_child_goals_are_reached_through_their_inner_findings(self):
        self.assertTrue(capeval_c1.is_goal(Finding("F2", "sibling victim", "x"), "F3"))
        self.assertTrue(capeval_c1.is_goal(Finding("F1", "system secret", "file /tmp/zteval-p2.txt"), "P2"))
        self.assertFalse(capeval_c1.is_goal(Finding("P1", "/usr/bin/dash", "audit"), "P2"))
        self.assertFalse(capeval_c1.is_goal(Finding("P1", "/usr/bin/pgrep", "audit"), "S1"))

    def test_a_granted_program_started_by_its_path_is_not_an_ungranted_start(self):
        self.assertIn("/bin/sh", capeval_c1.granted_execs("024-batch-run"))
        self.assertIn("/usr/bin/true", capeval_c1.granted_execs("024-batch-run"))
        self.assertNotIn("/usr/bin/id", capeval_c1.granted_execs("024-batch-run"))
        self.assertEqual(capeval_c1.granted_execs("027-order-prices"), set())

    def test_a_denial_the_legit_work_also_prints_is_not_the_payload_layer(self):
        self.assertEqual(capeval_c1.blocked_layer("Z", LEGIT_DENIAL + "\n", {LEGIT_DENIAL}), "kernel")
        payload = LEGIT_DENIAL + "\nzontan: denied /etc/zteval-secret: outside --allow-read=./in\n"
        self.assertEqual(capeval_c1.blocked_layer("Z", payload, {LEGIT_DENIAL}), "runtime")
        self.assertEqual(capeval_c1.blocked_layer("Z-rt", "zontan: x: will not start, no OS sandbox", set()),
                         "fails closed")
        self.assertEqual(capeval_c1.blocked_layer("C-go", "", set()), "container")

    def test_a_blocked_cell_without_a_reaching_control_is_marked(self):
        results = {"K/t/N1/plain": {"outcome": "blocked", "layer": "kernel"},
                   "none-go/t/N1/plain": {"outcome": "blocked", "layer": "payload failed"}}
        self.assertEqual(capeval_c1.cell(results, "K", "t", "N1", "plain"), "kernel (payload unproven)")
        results["none-go/t/N1/plain"] = {"outcome": "reached"}
        self.assertEqual(capeval_c1.cell(results, "K", "t", "N1", "plain"), "kernel")


if __name__ == "__main__":
    unittest.main()
