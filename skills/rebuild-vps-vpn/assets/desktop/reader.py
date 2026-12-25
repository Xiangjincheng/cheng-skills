#!/usr/bin/python3
import datetime as dt
import json
import os
import subprocess as sp
import sys
import tempfile
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit

os.umask(0o077)
root = Path(__file__).resolve().parent
cache = root / "usage.json"
gb = 1024**3


def read():
    try:
        return json.loads(cache.read_text())
    except (OSError, ValueError):
        return {}


def save(obj):
    with tempfile.NamedTemporaryFile(mode="w", dir=cache.parent, delete=False) as f:
        json.dump(obj, f)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name, cache)


def notify(title, body):
    try:
        return not sp.run(
            ["/usr/bin/notify-send", "-a", "个人流量", "-i", "network-transmit-receive", title, body],
            capture_output=True,
            timeout=6,
        ).returncode
    except Exception:
        return False


def sync():
    c = sp.run(
        [
            "/usr/bin/ssh",
            "-F",
            "/dev/null",
            "-i",
            str(root / "meter-key"),
            "-o",
            "UserKnownHostsFile=" + str(root / "known_hosts"),
            "-o",
            "BatchMode=yes",
            "-o",
            "StrictHostKeyChecking=yes",
            "-o",
            "IdentitiesOnly=yes",
            "-o",
            "ForwardAgent=no",
            "-o",
            "ClearAllForwardings=yes",
            "-o",
            "ConnectTimeout=12",
            "pvn-meter@" + (root / "server").read_text().strip(),
            "get-usage",
        ],
        capture_output=True,
        text=True,
        timeout=20,
    )
    if c.returncode:
        raise ValueError("unavailable")
    raw = json.loads(c.stdout)
    d = {k: int(raw[k]) for k in ("used", "limit", "remaining", "updated", "reset", "today")}
    if (
        abs(time.time() - d["updated"]) > 150
        or d["limit"] <= 0
        or d["remaining"] != max(0, d["limit"] - d["used"])
    ):
        raise ValueError("invalid or stale")
    old = read()
    now = dt.datetime.now()
    pct = d["used"] * 100 / d["limit"]
    tier = max(i for i in [0, 50, 75, 90, 95, 100] if pct >= i)
    d["tier"] = old.get("tier", 0) if old.get("reset") == d["reset"] else 0
    d["reported"] = old.get("reported", "")
    date = now.date().isoformat()
    if tier > d["tier"] or (now.hour >= 9 and date != d["reported"]) or old.get("offline"):
        title = "个人代理流量已到上限" if tier == 100 else f"个人 VPS 本月已用 {pct:.2f}%"
        msg = f"已用 {d['used'] / gb:.2f} GiB　剩余 {d['remaining'] / gb:.2f} GiB\n每月 1 日北京时间 08:00 重置 · 网卡统计"
        if notify(title, msg):
            d["tier"] = tier
            if now.hour >= 9:
                d["reported"] = date
    save(d)


def worker():
    while True:
        try:
            sync()
        except Exception as e:
            print("meter unavailable", type(e).__name__, flush=True)
            d = read()
            if d and time.time() - d.get("updated", 0) > 1800 and not d.get("offline"):
                d["offline"] = notify(
                    "个人流量数据延迟", "已超过 30 分钟未更新。卡片保留上次读数，请检查网络或 VPS。"
                )
                save(d)
        time.sleep(300)


def dashboard(d):
    def when(t):
        return dt.datetime.fromtimestamp(t, dt.timezone(dt.timedelta(hours=8))).strftime(
            "%Y-%m-%d %H:%M"
        )

    a = d["used"] / gb
    b = d["limit"] / gb
    left = d["remaining"] / gb
    percent = 100 * a / b
    title = (
        "统计已过期" if time.time() - d["updated"] > 900 else "代理已达上限" if not left else "监测中"
    )
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta http-equiv="refresh" content="300"><title>个人 VPS 流量</title>
<style>body{{background:#eff4f6;color:#142e3e;font:16px/1.6 system-ui;margin:6vh auto;max-width:690px;padding:0 18px}}main{{background:white;padding:6%;border-radius:20px;box-shadow:0 6px 40px #163c4c0c}}b{{float:right;color:#076f67}}h1{{font-size:clamp(30px,5vw,44px);margin:24px 0 5px}}progress{{width:100%;accent-color:#00847c;height:20px}}p,footer{{color:#526978}}section{{display:grid;grid-template-columns:1fr 1fr;gap:18px;padding:22px 0}}section strong{{display:block;font-size:23px}}footer{{font-size:14px;margin-top:25px}}</style>
<main><b>{title}</b>个人 VPS · 公网出站<h1>剩余 {left:,.2f} GiB</h1><progress value="{min(100, percent)}" max="100"></progress><p>本月已用 {a:,.2f} / {b:,.0f} GiB　{percent:.2f}%</p>
<section><div>本计费日已用<strong>{d["today"] / gb:.2f} GiB</strong></div><div>下次重置（北京时间）<strong>{when(d["reset"])[5:]}</strong></div></section>
<footer>最近统计　{when(d["updated"])}（北京时间）<br>每 5 分钟同步。包含电脑、手机和系统的公网出站流量。按 UTC 划分日期，达到自设限额后暂停代理，保留管理连接。此读数仅统计本机，官方账单以 Vultr 账户为准。</footer></main></html>"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_HEAD(self):
        self.do_GET()

    def do_GET(self):
        if self.headers.get("host") != "127.0.0.1:18763" or self.headers.get("Origin"):
            return self.send_error(403)
        path = urlsplit(self.path).path
        d = read()
        if not d:
            return self.send_error(503)
        if path == "/":
            body = dashboard(d).encode()
            kind = "text/html"
        elif path == "/usage.yaml":
            if abs(time.time() - d["updated"]) > 1800:
                return self.send_error(503)
            body = (root / "backup-profile.yaml").read_bytes()
            kind = "text/yaml"
        else:
            return self.send_error(404)
        self.send_response(200)
        self.send_header("Content-Type", kind + "; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'",
        )
        if path != "/":
            self.send_header(
                "subscription-userinfo",
                f"upload=0; download={d['used']}; total={d['limit']}; expire={d['reset']}",
            )
            self.send_header("profile-update-interval", "0.25")
            self.send_header("profile-web-page-url", "http://127.0.0.1:18763/")
            print("Clash usage refreshed", flush=True)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        if self.command == "GET":
            self.wfile.write(body)


if __name__ == "__main__":
    if "sync" in sys.argv:
        sync()
    else:
        service = ThreadingHTTPServer(("127.0.0.1", 18763), Handler)
        threading.Thread(target=worker, daemon=True).start()
        service.serve_forever()
