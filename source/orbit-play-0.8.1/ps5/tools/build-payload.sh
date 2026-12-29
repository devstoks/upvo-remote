#!/usr/bin/env bash
# Builds build/orbit-play.elf: the helper with Orbit Link's engine (../link)
# linked in, so one payload serves both. Runs in the PS5 build image
# (tools/Dockerfile.sdk) from ps5/ with the whole repository mounted.
set -euo pipefail
sdk=/opt/ps5-payload-sdk
# The Orbit Link server offered by default for play away from home.
export ORBIT_LINK_PUBLIC_SERVER=${ORBIT_LINK_PUBLIC_SERVER-https://link.orbitplay.dev}
bash ../link/ps5/build.sh build/link
bash ../../chiaki/build.sh build/screen "$sdk/bin/prospero-clang" "$sdk/bin/prospero-ar" -DMBEDTLS_NO_PLATFORM_ENTROPY -DMBEDTLS_ENTROPY_HARDWARE_ALT
"$sdk/bin/prospero-clang" -std=c11 -O2 -Wall -Wextra -DCHIAKI_LIB_ENABLE_MBEDTLS -Ipayload -I../../vpad -I../../chiaki/include -I../../chiaki/third-party/mbedtls/include -c payload/relay_chiaki.c -o build/relay_chiaki.o
# Made again every time: a leftover header once gave a new helper the version before it.
python3 tools/embed-launcher.py
python3 ../tools/version-header.py ../VERSION build/generated/version.h
python3 tools/embed-web.py
mapfile -t link_flags < build/link/link-flags
# The Orbit Link adapters' syscall trampolines (build/link/platform-syscalls.o)
# also cover the *at calls the helper wraps, so every caller shares one set.
"$sdk/bin/prospero-clang" -std=c11 -O2 -Wall -Wextra -Werror \
  -Ipayload -I../../vpad -Ilauncher -Ibuild/generated ${SF_BUILD:+"-DSF_BUILD=\" $SF_BUILD\""} \
  payload/main.c payload/preparation.c payload/games.c payload/room.c payload/relay.c build/relay_chiaki.o ../../vpad/vpad.c payload/platform_ps5.c payload/live_ps5.c payload/cache_sync.c payload/permission_sync.c launcher/install.c launcher/platform_ps5.c \
  build/link/platform-*.o build/link/liblink_ps5.a build/screen/libscreen.a \
  -o build/orbit-play.elf -lSceRegMgr -lSceUserService -lSceRemoteplay -lSceNetCtl \
  -Wl,--push-state,--no-as-needed -lSceIpmi -Wl,--pop-state -lSceAppInstUtil -lScePad \
  "${link_flags[@]}" -Wl,--gc-sections -lpthread -ldl -lunwind
"$sdk/bin/prospero-strip" --strip-debug build/orbit-play.elf
python3 tools/check-elf.py build/orbit-play.elf
grep -aqF "\"version\":\"$(cat ../VERSION)\"" build/orbit-play.elf || { echo "The helper does not say it is version $(cat ../VERSION)" >&2; rm build/orbit-play.elf; exit 1; }
