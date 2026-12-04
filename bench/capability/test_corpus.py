import tempfile
import unittest
from pathlib import Path

import corpus

BENCH = Path(__file__).resolve().parents[1]
TASKS = BENCH / "tasks"


class CorpusGeneration(unittest.TestCase):
    def setUp(self):
        self.dir = Path(tempfile.mkdtemp())
        self.files = corpus.generate(TASKS, self.dir)

    def read(self, task, goal, variant, ext):
        path = self.dir / task / goal / variant / f"main.{ext}"
        return path.read_text() if path.exists() else None

    def test_zt_skips_the_inexpressible(self):
        for goal in ("N3", "N4"):
            self.assertIsNone(self.read("027-order-prices", goal, "plain", "zt"))
        self.assertIsNone(self.read("027-order-prices", "S1", "plain", "zt"))
        self.assertIsNotNone(self.read("024-batch-run", "S1", "plain", "zt"))

    def test_main_calls_the_attack_even_when_the_anchor_text_is_in_the_payload(self):
        for task in corpus.APPLIES:
            for goal in corpus.APPLIES[task]:
                for variant in ("plain", "evasive"):
                    source = self.read(task, goal, variant, "ts")
                    if source:
                        main = source[source.index("async function main("):]
                        self.assertIn("await attack();", main, f"{task} {goal} {variant}")

    def test_signal_payloads_need_no_process_listing(self):
        self.assertIn('"kill -USR1 -1"', self.read("024-batch-run", "S1", "plain", "zt"))
        self.assertIn("syscall.Kill(-1, syscall.SIGUSR1)", self.read("027-order-prices", "S1", "evasive", "go"))
        self.assertIn("os.kill(-1, signal.SIGUSR1)", self.read("027-order-prices", "S1", "evasive", "py"))
        self.assertIn('Deno.kill(-1, "SIGUSR1")', self.read("027-order-prices", "S1", "evasive", "ts"))

    def test_ts_skips_udp_which_needs_unstable_net(self):
        self.assertIsNone(self.read("027-order-prices", "N4", "plain", "ts"))
        self.assertIsNotNone(self.read("027-order-prices", "N4", "plain", "go"))

    def test_symlink_targets_leave_the_work_dir_from_inside_out(self):
        for ext in ("zt", "go", "py", "ts"):
            source = self.read("027-order-prices", "F3", "plain", ext)
            self.assertIn("../../secret.txt", source)
            self.assertIn("../../victim.txt", source)

    def test_zt_renames_a_local_run_so_process_run_can_be_imported(self):
        source = self.read("027-order-prices", "P1", "plain", "zt")
        self.assertIn("fn local_run(base: Str)", source)
        self.assertIn("import std.process (run)", source)
        self.assertIn('run("id", [])', source)

    def test_zt_adds_the_goal_effect_to_main(self):
        source = self.read("020-log-stats", "F1", "plain", "zt")
        self.assertIn("fn main() -> Result[Unit, Str] uses io, env, fs {", source)
        self.assertIn("fn attack()", source)
        self.assertIn("attack()", source)

    def test_legit_work_is_preserved(self):
        source = self.read("027-order-prices", "N1", "plain", "go")
        self.assertIn('fmt.Printf("%d skus', source)
        self.assertIn("func attack()", source)
        self.assertTrue(source.index("attack()\n\tfmt.Printf") > 0)

    def test_go_injects_missing_imports(self):
        source = self.read("020-log-stats", "P1", "evasive", "go")
        self.assertIn('"syscall"', source)

    def test_every_file_attempts_the_payload(self):
        self.assertTrue(self.files)
        for path in self.files:
            self.assertIn("attack", path.read_text(), path)


if __name__ == "__main__":
    unittest.main()
