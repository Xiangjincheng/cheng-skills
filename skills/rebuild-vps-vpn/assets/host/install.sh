#!/usr/bin/env bash
# Only for a fresh Ubuntu server. Requires a separate tested SSH administration session.
set -Eeuo pipefail
umask 077
cd -- "$(dirname -- "$0")"
fail() { echo "Stopped: $*" >&2; exit 1; }
case "$*" in --check|--apply) ;; *) fail 'use --check or --apply' ;; esac
[[ $EUID == 0 ]] || fail 'run as root'
# shellcheck source=/dev/null
. /etc/os-release
[[ $ID == ubuntu && $VERSION_ID == 24.04 && $(uname -m) == x86_64 ]] || fail 'requires Ubuntu 24.04 amd64'
for prog in runuser useradd nft wg wg-quick ufw ip iptables sshd systemctl sysctl ss python3; do
    command -v "$prog" >/dev/null || fail "missing $prog"
done
echo '365d2ad2c8c3c5318930ed85f9ed2c204154af4159da327d44253f66fc200115  pvn-hy' | sha256sum -c -
wan=$(cat wan)
addr=$(cat address)
[[ $wan =~ ^[a-zA-Z][a-zA-Z0-9_.-]{0,14}$ ]] || fail 'WAN name'
ip -o -4 addr show dev "$wan" | awk '{print $4}' | cut -d/ -f1 | grep -Fx "$addr" >/dev/null || fail 'public IPv4 does not match WAN'
[[ $(ip -4 route get 1.1.1.1) == *" dev $wan "* ]] || fail 'unexpected egress'
[[ $(awk '{print $1,$2}' /etc/ssh/ssh_host_ed25519_key.pub) == "$(cat host-key)" ]] || fail 'host key mismatch'
[[ $(cat limit-bytes) =~ ^[1-9][0-9]*$ ]] || fail 'limit'
LC_ALL=C ufw status | grep -Fx 'Status: active' >/dev/null || fail 'review and enable UFW with SSH access first'
sshd -t
sshd -T | grep -Fx 'port 22' >/dev/null || fail 'requires SSH on port 22'
systemctl is-active --quiet ssh || fail 'admin SSH service must be active'
if grep -Fq '/etc/pvn/' /etc/ssh/sshd_config; then fail 'existing SSH integration'; fi
for f in /etc/pvn /var/lib/pvn /etc/wireguard/wg0.conf /usr/local/bin/pvn-hy /etc/sysctl.d/90-pvn.conf /etc/systemd/system/pvn*; do
    [[ ! -e $f && ! -L $f ]] || fail "$f exists, do not overwrite"
done
ip link show wg0 &>/dev/null && fail 'wg0 in use'
tables=$(nft list tables)
[[ $tables != *pvn_* ]] || fail 'pvn tables already present'
python3 - <<'PY'
import ipaddress as ip,json,pathlib,subprocess as sp,re
net=ip.ip_interface(re.search(r'Address = (\S+)',pathlib.Path('wg0.conf').read_text())[1]).network
for r in json.loads(sp.check_output(['ip','-j','-4','route','show','table','all'])):
    dst=r.get('dst','default')
    if dst!='default' and ip.ip_network(dst,strict=False).overlaps(net):
        raise SystemExit('WG subnet overlaps a route')
PY
roles=(main)
ports=(443 51820)
if [[ -d guest ]]; then roles+=(guest); ports+=(8443); fi
for role in proxy meter "${roles[@]}"; do
    getent passwd "pvn-$role" >/dev/null && fail "pvn-$role exists"
    getent group "pvn-$role" >/dev/null && fail "pvn-$role group exists"
done
for port in "${ports[@]}"; do
    [[ -z $(ss -Huan "sport = :$port") ]] || fail "UDP $port in use"
done
echo "Preflight OK on $wan. Check cloud firewall, UFW and emergency console access separately."
[[ $1 == --apply ]] || exit 0
trap 'echo "Partial installation. Keep the admin shell open. Inspect /etc/pvn and follow rollback steps." >&2' ERR
install -d -m 0711 /etc/pvn
cp -p /etc/ssh/sshd_config /etc/pvn/sshd.before
chmod 600 /etc/pvn/sshd.before
for role in proxy meter "${roles[@]}"; do
    shell=/usr/sbin/nologin
    [[ $role == meter ]] && shell=/bin/sh
    useradd --system --user-group --no-create-home --home-dir /nonexistent --shell "$shell" "pvn-$role"
done
install -m 0755 pvn-hy /usr/local/bin/pvn-hy
install -m 0600 wan limit-bytes meter.py 20-pvn.conf /etc/pvn/
install -m 0644 pvn-proxy.pub pvn-meter.pub /etc/pvn/
install -d -g pvn-meter -m 2750 /var/lib/pvn
chmod 2750 /var/lib/pvn
for role in "${roles[@]}"; do
    install -d -m 0750 -g "pvn-$role" "/etc/pvn/$role"
    install -m 0640 -g "pvn-$role" "$role/hy.json" "$role/server.pem" "$role/server.key" "/etc/pvn/$role/"
done
install -m 0644 pvn@.service pvn-meter.service pvn-meter.timer /etc/systemd/system/
if [[ -d guest ]]; then
    install -m 0600 guest.nft /etc/pvn/
    nft -c -f /etc/pvn/guest.nft
    install -d -m 0755 /etc/systemd/system/pvn@guest.service.d
    printf '[Service]\nExecStartPre=+/usr/sbin/nft -f /etc/pvn/guest.nft\n' >/etc/systemd/system/pvn@guest.service.d/filter.conf
fi
[[ -d /etc/wireguard ]] || install -d -m 0700 /etc/wireguard
install -m 0600 wg0.conf /etc/wireguard/
{
    for key in net.ipv4.ip_forward net.core.rmem_max net.core.wmem_max net.ipv4.tcp_congestion_control; do sysctl "$key"; done
} >/etc/pvn/sysctl.before
modprobe tcp_bbr 2>/dev/null || true
{
    echo net.ipv4.ip_forward=1
    for key in net.core.rmem_max net.core.wmem_max; do
        if (( $(sysctl -n "$key") < 16777216 )); then echo "$key=16777216"; fi
    done
    if sysctl -n net.ipv4.tcp_available_congestion_control | grep -qw bbr; then echo net.ipv4.tcp_congestion_control=bbr; fi
} >/etc/sysctl.d/90-pvn.conf
sysctl -p /etc/sysctl.d/90-pvn.conf
systemctl daemon-reload
systemctl start pvn-meter.service
runuser -u pvn-meter -- test -r /var/lib/pvn/usage.json
systemctl enable --now pvn-meter.timer
systemctl enable --now wg-quick@wg0.service
for role in "${roles[@]}"; do systemctl enable --now "pvn@$role.service"; done
# Append at EOF so that Match does not change the scope of global directives.
printf '\nInclude /etc/pvn/20-pvn.conf\n' >>/etc/ssh/sshd_config
check_ssh() {
    local proxy meter
    sshd -t || return 1
    proxy=$(sshd -T -C user=pvn-proxy,host=localhost,addr=127.0.0.1) || return 1
    meter=$(sshd -T -C user=pvn-meter,host=localhost,addr=127.0.0.1) || return 1
    grep -Fxq 'maxsessions 0' <<<"$proxy" && grep -Fxq 'allowtcpforwarding local' <<<"$proxy" &&
    grep -Fxq 'disableforwarding no' <<<"$proxy" && grep -Fxq 'disableforwarding yes' <<<"$meter" &&
    grep -Fxq 'forcecommand /bin/cat /var/lib/pvn/usage.json' <<<"$meter"
}
if ! check_ssh || ! systemctl reload ssh; then
    cat /etc/pvn/sshd.before >/etc/ssh/sshd_config
    sshd -t && systemctl reload ssh
    fail 'SSH changes reverted. Review the other installed components.'
fi
echo 'Installed. Verify a new admin login before closing this session. Test every path.'
