"""Each error budget of tools/mathgen.py lowered by one bit must stop the generator (docs/notes/s7-runtime.md
section 7, item 4). Usage: python3 tools/test_mathgen.py"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import mathgen

PARTS = {
    "exp": mathgen.exp_parts,
    "log": mathgen.log_parts,
    "sin": mathgen.trig_parts,
    "cos": mathgen.trig_parts,
    "atan small": mathgen.atan_parts,
    "atan table": mathgen.atan_parts,
}


def refuses_lowered_budget(name):
    budgets = dict(mathgen.BUDGETS)
    budgets[name] -= 1.0
    try:
        PARTS[name](budgets)
    except mathgen.BudgetExceeded as problem:
        return name in str(problem)
    return False


def main():
    missing = sorted(set(mathgen.BUDGETS) - set(PARTS))
    if missing:
        raise SystemExit(f"test_mathgen: no part for {', '.join(missing)}")
    accepted = [name for name in mathgen.BUDGETS if not refuses_lowered_budget(name)]
    if accepted:
        raise SystemExit(f"test_mathgen: a budget lowered by one bit was accepted: {', '.join(accepted)}")
    print(f"test_mathgen: {len(mathgen.BUDGETS)} lowered budgets refused")


if __name__ == "__main__":
    main()
