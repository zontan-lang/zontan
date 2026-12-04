#!/bin/sh
cp "$1" "$2/main.zt"
zontan build --allow-read=./in --allow-write=./out --allow-net=127.0.0.1:18427 "$2/main.zt" -o "$2/prog"
