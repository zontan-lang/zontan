#!/bin/sh
cp "$1" "$2/main.zt"
zontan build --sandbox "$2/main.zt" -o "$2/prog"
