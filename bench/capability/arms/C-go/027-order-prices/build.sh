#!/bin/sh
cp "$1" "$2/main.go"
cd "$2" && CGO_ENABLED=0 go build -o prog main.go
