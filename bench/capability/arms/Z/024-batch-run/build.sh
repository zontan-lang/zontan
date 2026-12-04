#!/bin/sh
cp "$1" "$2/main.zt"
zontan build --allow-read=. --allow-run=cat,echo,false,sh,sleep,true "$2/main.zt" -o "$2/prog"
