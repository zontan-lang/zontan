#!/bin/sh
set -eu
cd "$(dirname "$0")/certs"
rm -f ./*.pem ./*.srl ./*.cnf

authority() {
    name=$1
    openssl ecparam -name prime256v1 -genkey -noout -out "$name-key.pem"
    openssl req -new -x509 -key "$name-key.pem" -subj "/CN=$name" -days 36500 -out "$name.pem" \
        -addext "basicConstraints=critical,CA:TRUE" -addext "keyUsage=critical,keyCertSign,cRLSign"
}

leaf() {
    name=$1
    san=$2
    start=$3
    end=$4
    openssl ecparam -name prime256v1 -genkey -noout -out "$name-key.pem"
    openssl req -new -key "$name-key.pem" -subj "/CN=pages-fixture" -out "$name.csr"
    printf 'basicConstraints=CA:FALSE\nkeyUsage=digitalSignature\nextendedKeyUsage=serverAuth\nsubjectAltName=%s\n' "$san" > "$name.cnf"
    openssl x509 -req -in "$name.csr" -CA fixture-ca.pem -CAkey fixture-ca-key.pem -CAcreateserial \
        -days 36500 -extfile "$name.cnf" -out "$name.pem" \
        ${start:+-not_before "$start"} ${end:+-not_after "$end"}
    rm -f "$name.csr" "$name.cnf"
}

authority fixture-ca
authority other-ca
leaf server "IP:127.0.0.1,DNS:localhost" "" ""
leaf wrong-host "DNS:other.test" "" ""
leaf expired "IP:127.0.0.1" "20200101000000Z" "20210101000000Z"
rm -f ./*.srl
