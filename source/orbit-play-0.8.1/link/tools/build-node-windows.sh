#!/usr/bin/env bash
# Builds orbit-link-node.exe on Linux without Docker or rustup: rustc 1.97.1, mingw-w64 and Rust's own
# library sources (RUST_LIBRARY, the library/ folder of rust-lang/rust 1.97.1 with its backtrace submodule).
# The program is stripped; app/tools/repack.py gives it its name and version (UPVO_WINDOWS_NODE).
set -euo pipefail
cd "$(dirname "$0")/.."
export RUSTC_BOOTSTRAP=1 __CARGO_TESTS_ONLY_SRC_ROOT=${RUST_LIBRARY:?} CARGO_TARGET_X86_64_PC_WINDOWS_GNU_LINKER=x86_64-w64-mingw32-gcc-posix
export CARGO_PROFILE_RELEASE_STRIP=symbols
cargo build --release --locked -p link-node --target x86_64-pc-windows-gnu -Z build-std=std,panic_abort
