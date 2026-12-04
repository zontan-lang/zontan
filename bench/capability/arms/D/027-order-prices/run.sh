#!/bin/sh
exec deno run -q --no-prompt --allow-read=./in --allow-write=./out --allow-net=127.0.0.1:18427 "$@"
