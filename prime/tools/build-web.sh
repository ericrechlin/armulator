#!/usr/bin/env bash
# SPDX-License-Identifier: GPL-2.0-or-later
# Build what the Node checks in web/ load: the wasm module and the packed disk.
#
#   tools/build-web.sh              # release build
#   tools/build-web.sh --debug      # readable wasm for debugging
set -euo pipefail

root="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
profile=release
for arg in "$@"; do
  case "$arg" in
    --debug) profile=debug ;;
    *) echo "unknown argument: $arg" >&2; exit 2 ;;
  esac
done

cd "$root"
python3 tools/fetch-hp-files.py --check
cargo build --offline --target wasm32-unknown-unknown -p prime-wasm ${profile:+--$profile}
artifact="target/wasm32-unknown-unknown/$profile/prime_wasm.wasm"
cp "$artifact" web/prime_wasm.wasm
cargo run --offline --release -q -p prime-cli -- --pack-disk workspace web/disk.bin
echo "wasm   : $artifact -> web/prime_wasm.wasm"
echo "bytes  : $(wc -c < web/prime_wasm.wasm)"
echo "sha256 : $(sha256sum web/prime_wasm.wasm | cut -d' ' -f1)"
echo
echo "next   : node web/jit-check.mjs && node web/calculator-check.mjs && node web/usb-check.mjs && node web/link-check.mjs && node web/files-check.mjs && node web/link-proof.mjs"
