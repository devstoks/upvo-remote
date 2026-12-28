#!/bin/bash
# Linux, root. O app do computador no PS5 de um amigo, com o servidor Orbit Link real. Redes separadas (namespaces), ligadas por um cabo virtual.
set -euo pipefail
T=$(cd "$(dirname "$0")" && pwd); S=$T/../..; W=$(mktemp -d); BIN=${CARGO_TARGET_DIR:-$S/link/target}/release
clang -D_GNU_SOURCE -std=c11 -O2 -DSF_TEST -DSF_TEST_ANY -DSF_LIVE_TTL=15 -DRELAY_LINGER=1 -I"$S/../vpad" -I"$S/ps5/build/generated" -pthread "$S"/ps5/payload/{main,preparation,games,room,relay,relay_mock,platform_mock,vpad_mock}.c "$BIN/liblink_ps5.a" -ldl -lm -o "$W/helper"
cleanup() { kill $(jobs -p) 2>/dev/null || true; ip netns del op-ps5 2>/dev/null || true; ip netns del op-fone 2>/dev/null || true; rm -rf "$W"; }
trap cleanup EXIT
ip netns add op-ps5; ip netns add op-fone
ip link add op0 netns op-ps5 type veth peer name op1 netns op-fone
ip -n op-ps5 addr add 192.168.50.2/24 dev op0; ip -n op-fone addr add 192.168.50.3/24 dev op1
for n in op-ps5 op-fone; do ip -n $n link set lo up; done; ip -n op-ps5 link set op0 up; ip -n op-fone link set op1 up
mkdir "$W"/{server,ps5,fone}
export LC_ALL=C.UTF-8 ORBIT_LINK_NO_PORTMAP=1
ORBIT_LINK_HTTP=192.168.50.2:8080 ORBIT_LINK_UDP_PORT=41700 ORBIT_LINK_DATA=$W/server ORBIT_LINK_OPEN_NETWORKS=on ORBIT_LINK_RELAY=off \
  ORBIT_LINK_PUBLIC_HOST=192.168.50.2 ORBIT_LINK_ADMIN_PASSWORD=test-password-1234 ip netns exec op-ps5 "$BIN/orbit-link-server" >"$W/server.log" 2>&1 &
SF_TEST_ROOT=$W/ps5 SF_TEST_ACCOUNT_SETUP=1 SF_TEST_FIRMWARE=14.23 ip netns exec op-ps5 "$W/helper" >"$W/helper.out" &
sleep 2; CODE=$(grep -oE '\b[0-9]{6}\b' "$W/helper.out" | head -1)
ORBIT_PLAY_LINK_NODE=$BIN/orbit-link-node PYTHONPATH=$S/app ip netns exec op-fone python3 "$S/app/tests/away_friend.py" 192.168.50.2 "$CODE" http://192.168.50.2:8080 || { find "$W" -name "*.log" -exec tail -n 8 {} \;; exit 1; }
