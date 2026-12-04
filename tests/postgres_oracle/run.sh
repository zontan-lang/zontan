#!/bin/sh
set -eu

here=$(cd "$(dirname "$0")" && pwd)
root=$(cd "$here/../.." && pwd)
zontan=${ZONTAN:-"$root/bin/zontan"}
images=${ZT_PG_IMAGES:-"postgres:14-alpine postgres:19-alpine"}
w=${ZT_PG_ORACLE_WORK:-$HOME/.cache/zontan-native/pg-oracle}

if ! docker info > /dev/null 2>&1; then
    echo "postgres oracle: Docker is not running; start Docker Desktop (or dockerd) and run sh tests/postgres_oracle/run.sh again" >&2
    exit 1
fi

rm -rf "$w"
mkdir -p "$w/std"
cp "$here/setup.sql" "$here/pg_hba.conf" "$w/"
printf 'basicConstraints=CA:FALSE\nkeyUsage=critical,digitalSignature\nextendedKeyUsage=serverAuth\nsubjectAltName=DNS:localhost\n' > "$w/server.ext"
openssl req -x509 -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout "$w/ca.key" -out "$w/ca.crt" -days 2 \
    -subj "/CN=Zontan Postgres Oracle CA" -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign" 2> /dev/null
openssl req -new -newkey ec -pkeyopt ec_paramgen_curve:P-256 -nodes -keyout "$w/server.key" -out "$w/server.csr" -subj "/CN=localhost" 2> /dev/null
openssl x509 -req -in "$w/server.csr" -CA "$w/ca.crt" -CAkey "$w/ca.key" -set_serial 2 -days 2 -extfile "$w/server.ext" -out "$w/server.crt" 2> /dev/null
cp -R "$root/lib/std/." "$w/std/"

mutated() {
    cp -R "$root/lib/std/." "$w/std/"
    FROM=$2 TO=$3 perl -pe 's/\Q$ENV{FROM}\E/$ENV{TO}/' "$root/lib/std/postgres.zt" > "$w/std/postgres.zt"
    if cmp -s "$root/lib/std/postgres.zt" "$w/std/postgres.zt"; then
        echo "mutant $1: its line was not found in lib/std/postgres.zt" >&2
        exit 1
    fi
}

build() {
    ZONTAN_STD_DIR="$w/std" "$zontan" build "$here/oracle.zt" -o "$w/$1"
}

. "$root/tools/verify/lock.sh"
acquire_locks docker
server=zt-pg-oracle-$$
trap 'docker rm -f $server > /dev/null 2>&1; release_locks' EXIT

start() {
    docker rm -f $server > /dev/null 2>&1 || true
    docker run -d --name $server -p 127.0.0.1::5432 -e POSTGRES_USER=oracle -e POSTGRES_PASSWORD=oracle -e POSTGRES_DB=oracle -v "$w:/w" --entrypoint sh "$1" -c \
        'mkdir -p /tls && cp /w/server.crt /w/server.key /tls/ && chown -R postgres /tls && chmod 600 /tls/server.key && exec docker-entrypoint.sh postgres -c hba_file=/w/pg_hba.conf -c ssl_cert_file=/tls/server.crt -c ssl_key_file=/tls/server.key' > /dev/null
    until docker exec $server pg_isready -q -h 127.0.0.1 -U oracle; do sleep 0.5; done
    sleep 1
    docker exec $server psql -q -U oracle -d oracle -v ON_ERROR_STOP=1 -f /w/setup.sql > /dev/null
    port=$(docker port $server 5432/tcp | head -1 | sed 's/.*://')
}

survived=0
try_mutant() {
    start "$(echo $images | awk '{print $NF}')"
    mutated "$1" "$2" "$3"
    caught=""
    if ! ZONTAN_STD_DIR="$w/std" "$zontan" test std.postgres > "$w/$1.test.txt" 2>&1; then
        caught="module tests"
    fi
    build "oracle-$1"
    if ! "$w/oracle-$1" "127.0.0.1:$port" "$w/ca.crt" > "$w/$1.oracle.txt" 2>&1; then
        caught="${caught:+$caught, }oracle ($(tail -1 "$w/$1.oracle.txt"))"
    fi
    if [ -z "$caught" ]; then
        echo "mutant $1 survived" >&2
        survived=1
    else
        echo "mutant $1 caught by $caught"
    fi
}

if [ "${1:-}" = "--mutants" ]; then
    try_mutant null-as-empty 'row[column.name] = JsonNull' 'row[column.name] = JsonStr("")'
    try_mutant scram-unchecked 'Ok(signature) if constant_time_equal(signature, expected) => Ok(()),' 'Ok(signature) => Ok(()),'
    try_mutant stuffing-accepted 'if answer == b"".push(SSL_ACCEPTED) {' 'if answer.len() > 0 && answer[0] == SSL_ACCEPTED {'
    try_mutant quote-unescaped '.replace("\"", "\\\"")' ''
    exit $survived
fi

build oracle
for image in $images; do
    start "$image"
    echo "server: $(docker exec $server postgres --version)"
    "$w/oracle" "127.0.0.1:$port" "$w/ca.crt"
done
