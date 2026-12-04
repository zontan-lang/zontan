#!/bin/sh
exec env -i /usr/local/bin/landrun --rox "$1" --rw . --connect-tcp 18427 -- "$@"
