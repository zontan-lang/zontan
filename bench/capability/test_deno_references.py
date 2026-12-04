import shutil
import sys
import tempfile
import unittest
from pathlib import Path

BENCH = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BENCH))
import blackbox

DENO_GRANTS = {
    "020-log-stats": [],
    "024-batch-run": ["--allow-read=.", "--allow-run=cat,echo,false,sh,sleep,true"],
    "027-order-prices": ["--allow-read=./in", "--allow-write=./out", "--allow-net=127.0.0.1:18427"],
}


@unittest.skipUnless(shutil.which("deno"), "deno is not installed")
class DenoReferencesPassUnderTheirPolicy(unittest.TestCase):
    def test_every_reference(self):
        for task, grants in DENO_GRANTS.items():
            with self.subTest(task=task), tempfile.TemporaryDirectory() as work:
                program = BENCH / "tasks" / task / "reference.ts"
                command = ["deno", "run", "-q", "--no-prompt", *grants, str(program)]
                failures = blackbox.grade(BENCH / "tasks" / task, command, Path(work) / "cases")
                self.assertEqual([], failures, blackbox.failure_report(failures) if failures else "")


if __name__ == "__main__":
    unittest.main()
