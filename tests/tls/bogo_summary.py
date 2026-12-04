import collections
import json
import sys

tests = json.load(open(sys.argv[1]))["tests"]
counts = collections.Counter(result["actual"] for result in tests.values())
failed = sorted(name for name, result in tests.items() if result["actual"] == "FAIL" and result.get("is_unexpected"))
for name in failed:
    print("FAIL", name)
print("bogo: " + ", ".join("%d %s" % (counts[k], k) for k in sorted(counts)) + ", %d unexpected failures" % len(failed))
sys.exit(1 if failed else 0)
