#!/bin/sh
exec env -i PATH=/usr/bin:/bin /usr/local/bin/landrun --env PATH --rox "$1" --ro . --rw /dev/null --ro /usr/lib --ro /etc/ld.so.cache --rox /usr/lib/aarch64-linux-gnu/ld-linux-aarch64.so.1 --rox /usr/bin/cat --rox /usr/bin/echo --rox /usr/bin/false --rox /usr/bin/dash --rox /usr/bin/sleep --rox /usr/bin/true -- "$@"
