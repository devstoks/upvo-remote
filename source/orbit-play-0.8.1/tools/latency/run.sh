#!/bin/bash
# Measures how late the friends' picture and controls are, on a simulated internet (Linux, as root).
#   ./run.sh NAME UPLOAD_MBPS ONE_WAY_MS LOSS_PERCENT QUEUE_MS FRIENDS KBPS
# QL picks the quality: 3 Minimum (1300), 0 Recommended (3000), 1 High (6000), 2 Excellent (10000);
# KBPS must be the number that goes with it. The numbers in the README:
#   for q in "3 1300" "0 3000" "1 6000" "2 10000"; do set -- $q; QL=$1 ./run.sh "quality $1" 50 12 0.5 200 3 $2; done
# What is real: the PS5 helper's relay, the encrypted Orbit Link tunnel and the receiving code of the app.
# What is not: the PS5 (relay_mock.c makes the pictures) and the internet (network.py).
# It needs clang, ip, and in link/: cargo build --release -p link-node -p link-server -p link-ps5
set -u; HERE=$(cd "$(dirname "$0")" && pwd); S=$(cd "$HERE/../.." && pwd); W=$(mktemp -d); BIN=${BIN:-$S/link/target/release}
[ $# = 7 ] || { sed -n 3p "$0"; exit 2; }
(cd "$S/ps5" && python3 tools/embed-launcher.py && python3 ../tools/version-header.py ../VERSION build/generated/version.h && python3 tools/embed-web.py) >/dev/null || exit 1
python3 - "$S/ps5/payload/relay_mock.c" "$W/relay_mock.c" <<'P'
import sys
s=open(sys.argv[1]).read(); a="if (type == 'V') usleep(16000); }\n"; assert s.count(a)==1
s=s.replace(a,"if (type == 'V') { static FILE *when; if (!when) { char w[1024]; snprintf(w,sizeof w,\"%s/when\",getenv(\"SF_TEST_ROOT\")); when=fopen(w,\"w\"); } struct timespec t; clock_gettime(CLOCK_MONOTONIC,&t); fprintf(when,\"%u %.6f\\n\",(unsigned)data[5]<<24|(unsigned)data[6]<<16|(unsigned)data[7]<<8|data[8],(double)t.tv_sec+(double)t.tv_nsec/1e9); fflush(when); usleep(16000); } }\n").replace("#include <stdio.h>","#include <stdio.h>\n#include <time.h>",1)
open(sys.argv[2],"w").write(s)
P
clang -D_GNU_SOURCE -std=c11 -O2 -DSF_TEST -DSF_TEST_ANY -DSF_LIVE_TTL=15 -DRELAY_LINGER=1 -I"$S/../vpad" -I"$S/ps5/build/generated" -pthread "$S"/ps5/payload/{main,preparation,games,room,relay,platform_mock,vpad_mock}.c "$W/relay_mock.c" -I"$S/ps5/payload" "$BIN/liblink_ps5.a" -ldl -lm -o "$W/helper" || exit 1
cleanup() { kill $(jobs -p) 2>/dev/null; ip netns del lg-ps5; ip netns del lg-fone; ip netns del lg-net; rm -rf "$W"; } 2>/dev/null; trap cleanup EXIT
for n in lg-ps5 lg-fone lg-net; do ip netns add $n; ip -n $n link set lo up; done
ip link add op0 netns lg-ps5 type veth peer name n0 netns lg-net; ip link add op1 netns lg-fone type veth peer name n1 netns lg-net
ip -n lg-ps5 addr add 192.168.50.2/24 dev op0; ip -n lg-fone addr add 192.168.50.3/24 dev op1
ip -n lg-ps5 link set op0 up; ip -n lg-fone link set op1 up; ip -n lg-net link set n0 up; ip -n lg-net link set n1 up
ip netns exec lg-ps5 python3 "$HERE/offload.py" op0 >/dev/null 2>&1; ip netns exec lg-fone python3 "$HERE/offload.py" op1 >/dev/null 2>&1
ip netns exec lg-net python3 "$HERE/network.py" n0 n1 $2 100 $3 $4 $5 & 
mkdir "$W"/{server,ps5}; export LC_ALL=C.UTF-8 ORBIT_LINK_NO_PORTMAP=1
python3 - $7 > "$W/ps5/screen" <<'P'
import struct,sys,os,random
k=int(sys.argv[1]); out=sys.stdout.buffer; r=lambda t,d:t+struct.pack('>I',len(d))+d
out.write(r(b'I',struct.pack('>IB',48000,2))+r(b'H',b'\0\0\0\1\x67set'))
n=int(k*1000/8/60)
for i in range(60*40):
    key=i%240==0; size=n*5 if key else n
    out.write(r(b'V',b'\0\0\0\1'+(b'\x65' if key else b'\x41')+struct.pack('>I',i)+os.urandom(16)+b'\x55'*(size-25)))
P
ORBIT_LINK_HTTP=192.168.50.2:8080 ORBIT_LINK_UDP_PORT=41700 ORBIT_LINK_DATA=$W/server ORBIT_LINK_OPEN_NETWORKS=on ORBIT_LINK_RELAY=off ORBIT_LINK_PUBLIC_HOST=192.168.50.2 ORBIT_LINK_ADMIN_PASSWORD=test-password-1234 ip netns exec lg-ps5 "$BIN/orbit-link-server" >"$W/server.log" 2>&1 &
[ -n "${QL:-}" ] && echo "$QL" > "$W/ps5/screen-quality"
SF_TEST_SCREEN_KBPS=${7} SF_TEST_ROOT=$W/ps5 SF_TEST_ACCOUNT_SETUP=1 SF_TEST_FIRMWARE=14.23 ip netns exec lg-ps5 "$W/helper" >"$W/helper.out" &
sleep 2; CODE=$(grep -oE '\b[0-9]{6}\b' "$W/helper.out" | head -1)
[ -n "${LOG:-}" ] && trap 'cat "$W"/ps5/helper.log "$W"/ps5/asked-kbps | tail -30; cleanup' EXIT
NAME=$1 VIEW=$6 ROOTD=$W/ps5 ORBIT_PLAY_LINK_NODE=$BIN/orbit-link-node PYTHONPATH=$S/app timeout 120 ip netns exec lg-fone python3 -W ignore "$HERE/measure.py" 192.168.50.2 "$CODE" http://192.168.50.2:8080 2>"$W/err" || { tail -12 "$W/err"; tail -5 "$W"/ps5/helper.log; }
