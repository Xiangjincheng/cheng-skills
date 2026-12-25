#!/usr/bin/env python3
"""Check generated material locally, never display credentials or contact a node."""

import argparse
import hashlib
import ipaddress
import json
import re
import ssl
import subprocess
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlsplit

import yaml


def check(condition, message):
    if not condition:
        raise ValueError(message)


def pubkey(key):
    return subprocess.check_output(
        ["wg", "pubkey"], text=True, input=key + "\n", stderr=subprocess.PIPE
    ).strip()


def txt(path):
    return path.read_text().strip()


def profile(path):
    p = yaml.safe_load(txt(path))
    check(p["mode"] == "rule" and not p["allow-lan"] and not p["tun"]["enable"], "routing mode")
    check("GEOIP,CN,DIRECT" in p["rules"] and p["rules"][-1].startswith("MATCH,"), "direct routes")
    return p


def verify(out):
    server, pc, phone, guest = [out / x for x in ["server", "desktop", "phone", "guest"]]
    for f in [out, *out.rglob("*")]:
        check(not f.is_symlink() and not (f.stat().st_mode & 0o077), "permissions or symlink")
    subprocess.run(["bash", "-n", server / "install.sh"], check=True)
    ip = str(ipaddress.IPv4Address(txt(server / "address")))
    personal = profile(pc / "personal.yaml")
    backups = profile(pc / "usage/backup-profile.yaml")
    nodes = personal["proxies"]
    check(
        [p["type"] for p in nodes] == ["hysteria2", "ssh", "wireguard", "hysteria2", "ssh"], "node list"
    )
    check(all(p["server"] == ip for p in nodes), "server mismatch")
    check(f"IP-CIDR,{ip}/32,DIRECT,no-resolve" in personal["rules"], "endpoint loop")
    for i, suffix in [(0, ""), (2, "-AI")]:
        group = personal["proxy-groups"][i]
        check(
            group["type"] == "fallback"
            and group["proxies"] == ["VPS-QUIC" + suffix, "VPS-TCP" + suffix, "VPS-WG"],
            "fallback order",
        )
    check(backups["proxies"] == [nodes[1]], "meter profile must only reference SSH")
    check(nodes[1]["host-key"] == [txt(server / "host-key")], "SSH host key")
    check(txt(pc / "usage/known_hosts") == ip + " " + txt(server / "host-key"), "reader host key")
    for role, path in [("proxy", pc / "proxy-key"), ("meter", pc / "usage/meter-key")]:
        pub = subprocess.check_output(
            ["ssh-keygen", "-y", "-P", "", "-f", path], text=True, stderr=subprocess.PIPE
        ).split()[1]
        check(pub in txt(server / f"pvn-{role}.pub"), "SSH key mismatch")
    wg = txt(server / "wg0.conf")
    mobile = txt(phone / "wireguard.conf")
    sk = re.search(r"PrivateKey = (\S+)", wg)[1]
    mk = re.search(r"PrivateKey = (\S+)", mobile)[1]
    dk = nodes[2]["private-key"]
    check(len({sk, mk, dk}) == 3, "WG key reuse")
    check(pubkey(sk) == nodes[2]["public-key"] and pubkey(sk) in mobile, "WG public key")
    for key, addr in [(mk, re.search(r"Address = ([^/]+)", mobile)[1]), (dk, nodes[2]["ip"])]:
        check(f"PublicKey = {pubkey(key)}\nAllowedIPs = {addr}/32" in wg, "WG peer mismatch")
    check(
        f"Endpoint = {ip}:51820" in mobile and wg.count("PostUp") == wg.count("PostDown") == 6, "WG NAT"
    )
    check(guest.exists() == (server / "guest").exists(), "guest mismatch")
    clients = [("main", phone / "shadowrocket.txt", nodes[0], 443)]
    if guest.exists():
        gp = profile(guest / "clash.yaml")
        check(len(gp["proxies"]) == 1 and gp["proxies"][0]["type"] == "hysteria2", "guest nodes")
        clients += [("guest", guest / "v2raya.txt", gp["proxies"][0], 8443)]
        for f in guest.iterdir():
            check(f.name in {"clash.yaml", "v2raya.txt", "v2raya.png"}, "unexpected guest file")
            if f.suffix != ".png":
                check(
                    all(
                        s not in txt(f)
                        for s in [sk, mk, dk, nodes[0]["password"], "pvn-proxy", "PRIVATE KEY"]
                    ),
                    "credential leak",
                )
    for name, path, node, port in clients:
        folder = server / name
        auth = json.loads(txt(folder / "hy.json"))
        pin = hashlib.sha256(ssl.PEM_cert_to_DER_cert(txt(folder / "server.pem"))).hexdigest()
        uri = urlsplit(txt(path))
        params = parse_qs(uri.query)
        check(uri.scheme == "hysteria2" and uri.hostname == node["server"] == ip, "URI endpoint")
        check(auth["listen"] == "0.0.0.0:" + str(port) and uri.port == node["port"] == port, "HY2 port")
        check(unquote(uri.username) == node["password"] == auth["auth"]["password"], "HY2 auth")
        check(
            [pin] == params["pinSHA256"] == [node["fingerprint"]] and not node["skip-cert-verify"], "pin"
        )
        check(params["sni"] == [node["sni"]] and "insecure" not in params, "SNI")
    print("OK: file modes, role separation, routes, SSH, WireGuard, HY2 and URI pins")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("out", type=Path)
    try:
        verify(parser.parse_args().out)
    except ValueError as exc:
        raise SystemExit(
            "Bundle verification failed: " + str(exc) if type(exc) is ValueError else "Invalid value"
        ) from None
    except Exception as exc:
        raise SystemExit("Bundle verification failed: " + type(exc).__name__) from None
