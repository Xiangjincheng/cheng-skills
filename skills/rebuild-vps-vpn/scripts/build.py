#!/usr/bin/env python3
"""Offline, write-once material generation. No network, SSH sessions or service changes."""

import argparse
import hashlib
import ipaddress as ip
import json
import os
import re
import secrets
import shutil
import ssl
import subprocess as sp
from pathlib import Path
from urllib.parse import quote

import yaml

ASSETS = Path(__file__).resolve().parents[1] / "assets"
DNS = ["1.1.1.1", "1.0.0.1"]


def write(path, text):
    path.write_text(text.rstrip() + "\n", encoding="utf-8")
    path.chmod(0o600)


def run(*args, data=None):
    return sp.check_output(args, input=data, text=True, stderr=sp.PIPE).strip()


def wgkeys():
    priv = run("wg", "genkey")
    return priv, run("wg", "pubkey", data=priv + "\n")


def export(path, data, qr):
    write(path, data)
    if qr:
        import qrcode

        qrcode.make(data.strip()).save(str(path.with_suffix(".png")))


def tunnel(a, server, phone):
    net = a.subnet
    secret, pub = wgkeys()
    lines = [
        "[Interface]",
        f"Address = {net[1]}/24",
        "ListenPort = 51820",
        "MTU = 1380",
        "PrivateKey = " + secret,
    ]
    for addr in [net[2], net[3]]:
        for table, chain, rule in [
            ("", "FORWARD", f"-i %i -s {addr}/32 -o {a.wan} -j ACCEPT"),
            (
                "",
                "FORWARD",
                f"-i {a.wan} -o %i -d {addr}/32 -m conntrack --ctstate RELATED,ESTABLISHED -j ACCEPT",
            ),
            ("-t nat ", "POSTROUTING", f"-s {addr}/32 -o {a.wan} -j MASQUERADE"),
        ]:
            cmd = "-A" if table else "-I"
            lines += [
                f"PostUp = iptables {table}{cmd} {chain} {rule}",
                f"PostDown = iptables {table}-D {chain} {rule}",
            ]
    desktop, dp = wgkeys()
    mobile, mp = wgkeys()
    for addr, key in [(net[2], dp), (net[3], mp)]:
        lines += ["", "[Peer]", "PublicKey = " + key, f"AllowedIPs = {addr}/32"]
    write(server / "wg0.conf", "\n".join(lines))
    export(
        phone / "wireguard.conf",
        f"""[Interface]
PrivateKey = {mobile}
Address = {net[3]}/32
DNS = {", ".join(DNS)}
MTU = 1380

[Peer]
PublicKey = {pub}
Endpoint = {a.server}:51820
AllowedIPs = 0.0.0.0/0
PersistentKeepalive = 25""",
        a.qr,
    )
    return {
        "name": "VPS-WG",
        "type": "wireguard",
        "server": a.server,
        "port": 51820,
        "ip": str(net[2]),
        "private-key": desktop,
        "public-key": pub,
        "mtu": 1380,
        "allowed-ips": ["0.0.0.0/0"],
        "remote-dns-resolve": True,
        "dns": DNS,
        "persistent-keepalive": 25,
        "udp": True,
    }


def hy(a, server, client, role, port):
    folder = server / role
    folder.mkdir()
    sni = role + ".vpn.internal"
    password = secrets.token_urlsafe(32)
    run(
        "openssl",
        "req",
        "-x509",
        "-newkey",
        "ec",
        "-pkeyopt",
        "ec_paramgen_curve:prime256v1",
        "-nodes",
        "-keyout",
        folder / "server.key",
        "-out",
        folder / "server.pem",
        "-days",
        "825",
        "-subj",
        "/CN=" + sni,
        "-addext",
        f"subjectAltName=DNS:{sni},IP:{a.server}",
    )
    pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert((folder / "server.pem").read_text())).hexdigest()
    conf = {
        "listen": "0.0.0.0:" + str(port),
        "tls": {"cert": "server.pem", "key": "server.key"},
        "auth": {"type": "password", "password": password},
    }
    if role == "guest":
        conf["resolver"] = {
            "type": "tls",
            "tls": {"addr": "1.1.1.1:853", "sni": "cloudflare-dns.com", "timeout": "5s"},
        }
    write(folder / "hy.json", json.dumps(conf, indent=2))
    link = (
        f"hysteria2://{quote(password, safe='')}@{a.server}:{port}/?sni={sni}&pinSHA256={pin}#VPS-{role}"
    )
    export(client / ("shadowrocket.txt" if role == "main" else "v2raya.txt"), link, a.qr)
    return {
        "name": "VPS-QUIC",
        "type": "hysteria2",
        "server": a.server,
        "port": port,
        "sni": sni,
        "password": password,
        "fingerprint": pin,
        "skip-cert-verify": False,
        "udp": True,
        "ip-version": "ipv4",
    }


def profile(a, path, quic=None, tcp=None, wg=None, guest=False):
    nodes = [p for p in (quic, tcp, wg) if p]
    routing = []
    if len(nodes) > 1:
        groups = []
        for suffix in ("", "-AI"):
            names = []
            for node in list(nodes[:3]):
                if suffix and node is not wg:
                    node = dict(node, name=node["name"] + suffix)
                    nodes.append(node)
                names.append(node["name"])
            auto = "VPS-Auto" + suffix
            groups += [
                {
                    "name": auto,
                    "type": "fallback",
                    "proxies": names,
                    "url": "https://www.cloudflare.com/cdn-cgi/trace",
                    "interval": 120,
                    "timeout": 5500,
                    "lazy": False,
                    "max-failed-times": 2,
                },
                {"name": "VPS-Route" + suffix, "type": "select", "proxies": [auto] + names},
            ]
        route, ai = "VPS-Route", "VPS-Route-AI"
    else:
        groups = []
        route = ai = nodes[0]["name"]
    nets = [
        a.server + "/32",
        "0.0.0.0/8",
        "10.0.0.0/8",
        "100.64.0.0/10",
        "127.0.0.0/8",
        "169.254.0.0/16",
        "172.16.0.0/12",
        "192.168.0.0/16",
        "224.0.0.0/4",
    ]
    if not guest:
        nets += [str(v) for v in a.bypass]
    routing += [f"IP-CIDR,{n},DIRECT,no-resolve" for n in nets]
    routing += [
        f"IP-CIDR6,{n},DIRECT,no-resolve" for n in ["::1/128", "fc00::/7", "fe80::/10", "ff00::/8"]
    ]
    domains = ["lan", "local", "localhost", "home.arpa"] + ([] if guest else a.local_domain)
    routing += [f"DOMAIN-SUFFIX,{d},DIRECT" for d in domains]
    routing += ["GEOSITE,private,DIRECT", "DOMAIN-SUFFIX,cn,DIRECT", "GEOSITE,cn,DIRECT"]
    for domain in ["chatgpt.com", "openai.com", "oaistatic.com", "oaiusercontent.com"]:
        routing.append(f"AND,((NETWORK,tcp),(DOMAIN-SUFFIX,{domain})),{ai}")
    routing += [f"AND,((NETWORK,tcp),(GEOSITE,openai)),{ai}"]
    udp = wg["name"] if wg else ("REJECT" if tcp else route)
    routing += [
        f"AND,((NETWORK,udp),(GEOSITE,geolocation-!cn)),{udp}",
        f"GEOSITE,geolocation-!cn,{route}",
        "GEOIP,CN,DIRECT",
        f"NETWORK,udp,{udp}",
        f"MATCH,{route}",
    ]
    dns = {
        "enable": True,
        "ipv6": False,
        "enhanced-mode": "fake-ip",
        "fake-ip-range": "198.18.0.1/16",
        "fake-ip-filter": ["+." + d for d in domains],
        "nameserver": ["223.5.5.5", "119.29.29.29"],
        "proxy-server-nameserver": ["223.5.5.5"],
        "respect-rules": True,
    }
    if not guest and a.local_domain:
        dns["nameserver-policy"] = {"+." + d: ["system"] for d in a.local_domain}
    if wg or quic:
        dns.update({"fallback": DNS, "fallback-filter": {"geoip": True, "geoip-code": "CN"}})
    obj = {
        "mixed-port": 7890,
        "allow-lan": False,
        "mode": "rule",
        "ipv6": False,
        "log-level": "info",
        "tun": {"enable": False},
        "profile": {"store-selected": True},
        "dns": dns,
        "proxies": nodes,
        "proxy-groups": groups,
        "rules": routing,
    }
    write(path, yaml.safe_dump(obj, sort_keys=False))


def build(a):
    os.umask(0o077)
    a.out.mkdir(mode=0o700, exist_ok=False)
    server, pc, phone = (a.out / x for x in ("server", "desktop", "phone"))
    shutil.copytree(ASSETS / "host", server, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    pc.mkdir()
    phone.mkdir()
    usage = pc / "usage"
    shutil.copytree(ASSETS / "desktop", usage, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
    for k, v in [
        ("wan", a.wan),
        ("address", a.server),
        ("host-key", a.host_key),
        ("limit-bytes", str(a.limit_gib * 1024**3)),
    ]:
        write(server / k, v)
    write(usage / "server", a.server)
    write(usage / "known_hosts", a.server + " " + a.host_key)
    for role, key, options in [
        ("proxy", pc / "proxy-key", "restrict,port-forwarding"),
        ("meter", usage / "meter-key", 'restrict,command="/bin/cat /var/lib/pvn/usage.json"'),
    ]:
        run("ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", key, "-C", "pvn-" + role)
        write(server / ("pvn-" + role + ".pub"), options + " " + key.with_suffix(".pub").read_text())
    tcp = {
        "type": "ssh",
        "name": "VPS-TCP",
        "server": a.server,
        "port": 22,
        "username": "pvn-proxy",
        "private-key": "pvn-keys/proxy-key",
        "host-key": [a.host_key],
        "host-key-algorithms": ["ssh-ed25519"],
        "ip-version": "ipv4",
    }
    wg = tunnel(a, server, phone)
    main = hy(a, server, phone, "main", 443)
    profile(a, pc / "personal.yaml", main, tcp, wg)
    profile(a, usage / "backup-profile.yaml", tcp=tcp)
    if a.guest:
        dest = a.out / "guest"
        dest.mkdir()
        profile(a, dest / "clash.yaml", quic=hy(a, server, dest, "guest", 8443), guest=True)
    for f in a.out.rglob("*"):
        f.chmod(0o700 if f.is_dir() else 0o600)
    print("Generated private bundle in", a.out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--server", type=ip.IPv4Address, required=True)
    parser.add_argument("--wan", required=True)
    parser.add_argument(
        "--host-key", type=Path, required=True, help="Verified server Ed25519 public key file"
    )
    parser.add_argument("--limit-gib", type=int, required=True)
    parser.add_argument("--subnet", type=ip.IPv4Network, default="10.77.43.0/24")
    parser.add_argument("--bypass", type=ip.IPv4Network, action="append", default=[])
    parser.add_argument("--local-domain", action="append", default=[])
    parser.add_argument("--guest", action="store_true")
    parser.add_argument("--qr", action="store_true")
    a = parser.parse_args()
    if not re.fullmatch("[a-zA-Z][a-zA-Z0-9_.-]{0,14}", a.wan) or a.wan in ("lo", "wg0"):
        parser.error("invalid WAN")
    if a.limit_gib <= 0 or a.server.is_multicast or a.server.is_loopback or a.server.is_unspecified:
        parser.error("check IPv4 and quota")
    private = ["10.0.0.0/8", "172.16.0.0/12", "192.168.0.0/16"]
    if a.subnet.prefixlen != 24 or not any(a.subnet.subnet_of(ip.ip_network(p)) for p in private):
        parser.error("use an unused RFC1918 /24")
    if any(n.overlaps(a.subnet) or n.prefixlen == 0 for n in a.bypass) or a.server in a.subnet:
        parser.error("bypass or endpoint conflicts with tunnel")
    if any(not re.fullmatch(r"[A-Za-z0-9-]+(\.[A-Za-z0-9-]+)*", d) for d in a.local_domain):
        parser.error("bad local suffix")
    a.server = str(a.server)
    root = Path(__file__).resolve().parents[1]
    if a.out.resolve().is_relative_to(root) or a.out.exists() or a.out.is_symlink():
        parser.error("supply a NEW path outside this skill")
    parts = a.host_key.read_text().split()
    if len(parts) < 2 or parts[0] != "ssh-ed25519":
        parser.error("expected verified Ed25519 host public key")
    a.host_key = " ".join(parts[:2])
    run("ssh-keygen", "-lf", "-", data=a.host_key + "\n")
    build(a)


if __name__ == "__main__":
    main()
