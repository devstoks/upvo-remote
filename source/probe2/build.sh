#!/usr/bin/env bash
# Compila releases/upvo-sonda-2.elf. PS5_PAYLOAD_SDK: o SDK com suporte ao 14.23 (docs/).
set -euo pipefail
cd "$(dirname "$0")"; sdk=${PS5_PAYLOAD_SDK:-/opt/ps5-payload-sdk}; mkdir -p ../../build/probe2
python3 -c "
import json;t=open('page.html',encoding='utf-8').read()
open('../../build/probe2/page.h','w',encoding='utf-8').write('static const char page[] =\n'+'\n'.join('\"'+''.join('\\\\\"' if c=='\"' else '\\\\\\\\' if c=='\\\\' else c for c in l)+'\\\\n\"' for l in t.splitlines())+';\n')"
"$sdk/bin/prospero-clang" -std=c11 -O2 -Wall -Wextra -Werror -I../vpad -I../../build/probe2 probe.c ps5.c ../vpad/vpad.c -o ../../releases/upvo-sonda-2.elf -lScePad -lSceUserService -lSceNetCtl -lpthread -ldl
"$sdk/bin/prospero-strip" --strip-debug ../../releases/upvo-sonda-2.elf
