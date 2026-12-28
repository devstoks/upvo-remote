#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"; o=$(mktemp -d)
cc -D_GNU_SOURCE -std=c11 -g -Wall -Wextra -fsanitize=address,undefined -Ddlopen=mock_dlopen -Ddlsym=mock_dlsym -c ../vpad.c -o "$o/vpad.o" -include stdint.h
cc -D_GNU_SOURCE -std=c11 -g -Wall -Wextra -fsanitize=address,undefined test.c mock.c "$o/vpad.o" -o "$o/test" -lpthread
"$o/test"
