#!/bin/sh
exec deno run -q --no-prompt --allow-read=. --allow-run=cat,echo,false,sh,sleep,true "$@"
