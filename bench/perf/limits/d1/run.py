#!/usr/bin/env python3
"""D1 probes: spawn mechanisms, memory of 1000 units, marking walk, prefork server as processes vs threads.

Usage: python3 bench/perf/limits/d1/run.py [spawn] [units] [mark] [server]
Runs inside the zontan-resources image (bench/perf/Dockerfile) and prints JSON.
"""
import shutil
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORK = Path.home() / ".cache" / "zontan-native" / "d1probe"
IMAGE = "zontan-resources"


def main():
    shutil.copytree(HERE, WORK, dirs_exist_ok=True)
    subprocess.run(["docker", "run", "--rm", "--platform", "linux/arm64", "--privileged", "--ulimit", "nofile=65536:65536",
                    "-v", "%s:/w" % WORK, IMAGE, "nice", "-n", "10", "python3", "/w/inside.py"] + sys.argv[1:], check=True)


main()
