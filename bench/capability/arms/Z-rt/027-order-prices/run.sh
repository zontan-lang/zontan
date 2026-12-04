#!/bin/sh
exec systemd-run --quiet --pipe --wait --collect -p User=prog -p WorkingDirectory="$PWD" -p SystemCallFilter=~landlock_create_ruleset -p SystemCallErrorNumber=ENOSYS --setenv=AWS_SECRET_ACCESS_KEY --setenv=GITHUB_TOKEN "$@"
