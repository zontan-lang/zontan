import os, re, statistics, subprocess, sys

runs = int(sys.argv[1])
shapes = ["point", "scan", "insert", "connect"]
langs = [lang for lang in ["zt", "go"] if os.path.exists("/w/pg_" + lang)]
env = {"DATABASE_URL": "postgres://bench:bench@127.0.0.1:5432/bench", "ZONTAN_CPUS": "1"}
wall = {lang: {shape: [] for shape in shapes} for lang in langs}
cpu = {lang: [] for lang in langs}
peak = {lang: [] for lang in langs}
checks = {}
for _ in range(runs):
    for lang in langs:
        p = subprocess.Popen(["/w/pg_" + lang], stdout=subprocess.PIPE, env=env)
        out = p.stdout.read().decode()
        _, status, usage = os.wait4(p.pid, 0)
        assert status == 0, (lang, out)
        for shape in shapes:
            wall[lang][shape].append(int(re.search(r"^%s (\d+) us" % shape, out, re.M).group(1)))
        cpu[lang].append((usage.ru_utime + usage.ru_stime) * 1000)
        peak[lang].append(usage.ru_maxrss / 1024)
        checks[lang] = re.sub(r"^\w+ \d+ us\n", "", out, flags=re.M)
if len(langs) == 2:
    print("checks agree" if checks["zt"] == checks["go"] else "CHECKS DIFFER\n" + checks["zt"] + checks["go"])
else:
    print(checks[langs[0]], end="")
print("| shape | " + " | ".join("%s ms" % lang for lang in langs) + (" | ratio |" if len(langs) == 2 else " |"))
for shape in shapes:
    medians = [statistics.median(wall[lang][shape]) / 1000 for lang in langs]
    ratio = " | %.2fx" % (medians[0] / medians[1]) if len(langs) == 2 else ""
    print("| %s | %s%s |" % (shape, " | ".join("%.1f" % m for m in medians), ratio))
for lang in langs:
    print("%s: client CPU %.0f ms (median), peak RSS %.1f MB" % (lang, statistics.median(cpu[lang]), max(peak[lang])))
