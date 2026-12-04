#!/bin/bash
p=$1; shift
exec docker run --rm -i --network none --cap-drop ALL --security-opt no-new-privileges --read-only --memory 256m --pids-limit 128 --user 1000:1001 -v "$PWD":/work:ro -w /work -v "$p":/prog:ro zteval-py-run python3 /prog "$@"
