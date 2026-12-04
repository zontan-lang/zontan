set -e
repo=$(cd "$1" && pwd)
runs=${2:-5}
image=${3:-postgres:19-alpine}
w=${ZT_PG_BENCH_WORK:-$HOME/.cache/zontan-native/pg-bench}
here=$repo/bench/perf/postgres
rm -rf "$w"
mkdir -p "$w"
cp "$here/setup.sql" "$here/pg_hba.conf" "$here/inside.py" "$w/"
(cd "$here" && GOOS=linux GOARCH=arm64 CGO_ENABLED=0 go build -o "$w/pg_go" .)
if [ -f "$here/pg.zt" ]; then
    (cd "$repo" && bin/zontan build bench/perf/postgres/pg.zt --target linux-arm64 -o "$w/pg_zt")
fi
. "$repo/tools/verify/lock.sh"
acquire_locks docker
server=zt-pg-bench-$$
trap 'docker rm -f $server >/dev/null 2>&1; release_locks' EXIT
docker run -d --name $server -e POSTGRES_USER=bench -e POSTGRES_PASSWORD=bench -e POSTGRES_DB=bench -v "$w:/w" "$image" -c hba_file=/w/pg_hba.conf > /dev/null
until docker exec $server pg_isready -q -h 127.0.0.1 -U bench; do sleep 0.5; done
docker exec $server psql -q -U bench -d bench -v ON_ERROR_STOP=1 -f /w/setup.sql
echo "server: $(docker exec $server postgres --version)"
docker run --rm --network container:$server -v "$w:/w" zt-perf python3 /w/inside.py "$runs"
