#!/usr/bin/env bash
# build.sh PASTA COMPILADOR AR [opções]: monta PASTA/libscreen.a
set -euo pipefail
out=$(mkdir -p "$1" && cd "$1" && pwd); cc=$2; ar=$3; shift 3; cd "$(dirname "$0")"
include=(-Iinclude -Isrc -Iprotobuf -Ithird-party/nanopb -Ithird-party/jerasure/include -Ithird-party/gf-complete/include -Ithird-party/mbedtls/include)
gf=(third-party/gf-complete/src/{gf,gf_wgen,gf_w4,gf_w8,gf_w16,gf_w32,gf_w64,gf_w128,gf_rand,gf_general,gf_cpu}.c)
newest=$(ls -t $(find include src protobuf -name "*.h") | head -1)     # a changed header rebuilds everything
pids=(); objects=()
for file in remote-stubs.c src/*.c protobuf/takion.pb.c third-party/nanopb/*.c third-party/jerasure/src/{galois,jerasure,reed_sol,cauchy,liberation}.c "${gf[@]}" third-party/mbedtls/library/*.c; do
  object=$out/$(tr / _ <<<"$file").o; objects+=("$object")
  [ "$object" -nt "$file" ] && [ "$object" -nt "$newest" ] && continue
  "$cc" "$@" -O2 -w -ffunction-sections -fdata-sections -DCHIAKI_LIB_ENABLE_MBEDTLS "${include[@]}" -c "$file" -o "$object" & pids+=($!)
  [ ${#pids[@]} -lt 4 ] || { for p in "${pids[@]}"; do wait "$p"; done; pids=(); }
done
for p in "${pids[@]}"; do wait "$p"; done
"$ar" rcs "$out/libscreen.a" "${objects[@]}"
