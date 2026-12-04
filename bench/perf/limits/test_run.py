import unittest

import run


class ProbeSourcesTest(unittest.TestCase):
    def test_every_mode_has_a_name(self):
        stats = (run.HERE / "stats.zt").read_text()
        self.assertEqual(len(run.STATS_NAMES), stats.count("mode == ") + 1)
        math = (run.HERE / "math.zt").read_text()
        self.assertEqual(len(run.MATH_NAMES), math.count("which == ") + 1)


if __name__ == "__main__":
    unittest.main()
