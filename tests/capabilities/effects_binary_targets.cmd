build --target linux-arm64 --allow-run=git ok.zt -o {work}/linux
effects {work}/linux
build --target linux-x86-64 --allow-run=git ok.zt -o {work}/x64
effects {work}/x64
build --target macos-arm64 --allow-run=git ok.zt -o {work}/mac
effects {work}/mac
build --target wasm ok.zt -o {work}/ok.wasm
effects {work}/ok.wasm --json
