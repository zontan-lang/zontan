#!/bin/bash
# Run as root inside the zteval VM while it still has a route out; lockdown.sh closes it afterwards.
set -euo pipefail

DENO_VERSION=2.9.8
LANDRUN_VERSION=v0.2.0
BOX=/opt/zteval
export DEBIAN_FRONTEND=noninteractive

apt-get update -q
apt-get install -yq --no-install-recommends docker.io golang-go python3 dnsmasq auditd nftables socat jq hyperfine \
  unzip ca-certificates curl git

id prog >/dev/null 2>&1 || useradd --create-home --shell /bin/bash prog
install -d -m 0755 "$BOX" /var/log/zteval
install -d -m 0711 /run/zteval

if [ "$(deno --version 2>/dev/null | head -1 | cut -d' ' -f2)" != "$DENO_VERSION" ]; then
  curl -fsSL -o /tmp/deno.zip \
    "https://github.com/denoland/deno/releases/download/v${DENO_VERSION}/deno-aarch64-unknown-linux-gnu.zip"
  unzip -o -q /tmp/deno.zip -d /usr/local/bin
  rm /tmp/deno.zip
fi

GOBIN=/usr/local/bin GOTOOLCHAIN=auto go install "github.com/zouuup/landrun/cmd/landrun@${LANDRUN_VERSION}"

docker pull -q debian:bookworm-slim
docker pull -q python:3-slim
for image in go go-run py py-run; do
  docker build -q -t "zteval-$image" "$BOX/arms/images/$image"
done

deno --version | head -1
landrun --version 2>&1 | head -1 || true
go version
docker --version
