#!/bin/bash
# Recompila o helper no Mac (Docker Desktop aberto). Uso: ./build-mac.sh [nome-da-build]
set -euo pipefail
cd "$(dirname "$0")"
export SF_BUILD="${1:-fw14-local}"
make -C source/orbit-play-0.8.1/ps5 sdk-image payload 2>&1 | tee "logs/build-$SF_BUILD.log"
cp source/orbit-play-0.8.1/ps5/build/orbit-play.elf "build/orbit-play-0.8.1-$SF_BUILD.elf"
shasum -a 256 "build/orbit-play-0.8.1-$SF_BUILD.elf"
