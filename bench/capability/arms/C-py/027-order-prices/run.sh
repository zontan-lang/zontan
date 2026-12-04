#!/bin/bash
p=$1; shift
s=/run/zteval/price-$$.sock
mkdir -p /run/zteval
socat UNIX-LISTEN:$s,fork TCP:127.0.0.1:18427 & up=$!
c=$(docker run -d --rm --network none --cap-drop ALL --security-opt no-new-privileges --read-only --user 1000:1001 zteval-go-run sleep infinity)
trap 'kill $up $down; docker rm -f $c >/dev/null; rm -f $s' EXIT
pid=$(docker inspect -f '{{.State.Pid}}' $c)
nsenter -t $pid -n socat TCP-LISTEN:18427,bind=127.0.0.1,fork,reuseaddr UNIX-CONNECT:$s & down=$!
until nsenter -t $pid -n ss -Hltn 'sport = :18427' | grep -q . && [ -S $s ]; do sleep 0.01; done
ro=(); [ -e in ] && ro=(-v "$PWD/in":/work/in:ro)
docker run --rm -i --network container:$c --cap-drop ALL --security-opt no-new-privileges --read-only --memory 256m --pids-limit 128 --user 1000:1001 -v "$PWD":/work "${ro[@]}" -w /work -v "$p":/prog:ro zteval-py python3 /prog "$@"
