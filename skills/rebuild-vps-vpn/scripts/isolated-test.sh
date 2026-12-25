#!/usr/bin/env bash
# Linux only. No network on the host is configured. Only synthetic data enter the namespace.
set -euo pipefail
umask 077
[[ $# == 2 && $EUID != 0 ]] || { echo 'Run as a normal user: bash scripts/isolated-test.sh /path/to/pvn-hy /path/to/mihomo'; exit 2; }
S=$(cd "$(dirname "$0")" && pwd)
D=$(mktemp -d)
trap 'rm -rf -- "$D"' EXIT
install -m 700 "$1" "$D/hy"
install -m 700 "$2" "$D/mihomo"
echo "365d2ad2c8c3c5318930ed85f9ed2c204154af4159da327d44253f66fc200115  $D/hy" | sha256sum -c -
ssh-keygen -q -t ed25519 -N '' -f "$D/host"
export PYTHONDONTWRITEBYTECODE=1
python3 "$S/build.py" --server 192.0.2.10 --wan eth0 --host-key "$D/host.pub" --limit-gib 40 --guest --out "$D/demo"
python3 "$S/verify.py" "$D/demo"
cd "$D"
unshare -Urn -- bash -seu -o pipefail <<'NS'
ip link set lo up
ip addr add 192.0.2.10/32 dev lo
ip addr add 192.0.2.20/32 dev lo
ip link add wg0 type wireguard
wg setconf wg0 <(wg-quick strip demo/server/wg0.conf)
test "$(wg show wg0 peers | wc -l)" -eq 2
ip link set wg0 up
ip link add wgphone type wireguard
wg setconf wgphone <(wg-quick strip demo/phone/wireguard.conf)
ip link set wgphone up
for attempt in 1 2 3 4 5 6 7 8 9 10; do
    if wg show wgphone latest-handshakes | awk '$2 > 0 {ok=1} END {exit !ok}'; then break; fi
    sleep 0.5
done
wg show wg0 latest-handshakes | awk '$2 > 0 {ok=1} END {exit !ok}'
echo "OK: WireGuard phone handshake (attempt $attempt)"
sed 's/"pvn-guest"/0/g' demo/server/guest.nft | nft -f -
nft delete table inet pvn_guest
PYTHONPATH="$PWD/demo/server" python3 -c 'import meter; print(meter.rules("eth0","0, 1, 2",True))' | nft -f -
nft list table inet pvn_quota | grep -q 51820
nft delete table inet pvn_quota
echo 'OK: WireGuard peer load and nftables'
mkdir web core
echo pvn-ok >web/index.html
trap 'kill $(jobs -pr) 2>/dev/null || true' EXIT
python3 -m http.server --bind 192.0.2.20 --directory web 18080 >http.log 2>&1 &
for side in main guest; do
  ( cd "demo/server/$side"; exec ../../../hy server -c hy.json ) >"hy-$side.log" 2>&1 &
done
for role in main guest wrong; do
  python3 - "$role" <<'PY'
from pathlib import Path
import yaml,sys
src = 'desktop/personal.yaml' if sys.argv[1]=='main' else 'guest/clash.yaml'
node = yaml.safe_load((Path('demo')/src).read_text())['proxies'][0]
if sys.argv[1]=='wrong':
    node['fingerprint']='0'*64
Path('smoke.yaml').write_text(yaml.safe_dump({'proxies':[node], 'mixed-port':17890, 'rules':['MATCH,VPS-QUIC']}))
PY
  ./mihomo -d "$PWD/core" -f "$PWD/smoke.yaml" >"$role.log" 2>&1 &
  client=$!
  sleep 0.7
  if curl -qfs --max-time 7 --noproxy '' --proxy http://127.0.0.1:17890 http://192.0.2.20:18080/ | grep -q pvn-ok; then
      test "$role" != wrong
      echo "OK: $role HY2 request"
  else
      test "$role" = wrong
      grep -qi 'fingerprint' wrong.log
      echo 'OK: incorrect certificate pin rejected'
  fi
  kill "$client"
  wait "$client" || true
done
NS
