#!/bin/bash
# Linux, root. O PS5 e o celular em redes separadas (namespaces), ligadas por um cabo virtual.
set -euo pipefail
T=$(cd "$(dirname "$0")" && pwd); S=$T/../../orbit-play-0.8.1; W=$(mktemp -d); BIN=${CARGO_TARGET_DIR:-$S/link/target}/release
JSON=${JSON_JAR:-/usr/share/java/json-android.jar}; KOTLINC=${KOTLINC:-kotlinc}
"$KOTLINC" "$T"/FlowTest.kt "$T"/../overlay/android/app/src/main/java/com/metallic/chiaki/orbit/{OrbitHelper,OrbitFlow,NativeLink}.kt -cp "$JSON" -include-runtime -d "$W/t.jar" 2>&1 | grep -v "^warning" || true
clang -D_GNU_SOURCE -std=c11 -O2 -DSF_TEST -DSF_TEST_ANY -DSF_LIVE_TTL=15 -I"$S/ps5/build/generated" -pthread "$S"/ps5/payload/{main,preparation,games,platform_mock}.c "$BIN/liblink_ps5.a" -ldl -lm -o "$W/helper"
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
ip netns exec op-fone java -Djava.library.path="$BIN" -cp "$W/t.jar:$JSON" FlowTestKt 192.168.50.2 "$CODE" "$W/fone" http://192.168.50.2:8080 || { cat "$W/helper.out"; find "$W" -name "*.log" -exec tail -n 8 {} \;; exit 1; }
echo "--- log do helper"; find "$W/ps5" -name helper.log -exec cat {} +
