#!/usr/bin/python3
import calendar
import datetime as dt
import fcntl
import json
import os
import pwd
import subprocess as sp
import tempfile
from pathlib import Path

BASE = Path("/var/lib/pvn")
CONF = Path("/etc/pvn")


def compute(old, tx, boot, now, limit):
    if limit <= 0 or tx < 0:
        raise ValueError("bad meter inputs")
    month, day = now.strftime("%Y-%m"), now.date().isoformat()
    end = now.replace(
        day=calendar.monthrange(now.year, now.month)[1], hour=0, minute=0, second=0, microsecond=0
    ) + dt.timedelta(days=1)
    delta = tx
    if boot == old.get("boot") and tx >= old["last_tx"]:
        delta -= old["last_tx"]
    used = (old["used"] if old.get("month") == month else 0) + delta
    today = (old["today"] if old.get("day") == day else 0) + delta
    return dict(
        used=used,
        limit=limit,
        remaining=max(0, limit - used),
        blocked=used >= limit,
        month=month,
        day=day,
        today=today,
        last_tx=tx,
        boot=boot,
        reset=int(end.timestamp()),
        updated=int(now.timestamp()),
    )


def rules(wan, ids, guest):
    ports = "443, 51820" + (", 8443" if guest else "")
    return f'''table inet pvn_quota {{
 chain out {{
  type filter hook output priority -35; policy accept;
  oifname "{wan}" udp sport {{ {ports} }} counter drop
  oifname "{wan}" meta skuid {{ {ids} }} counter drop
 }}
 chain incoming {{
  type filter hook input priority -35; policy accept;
  iifname "{wan}" udp dport {{ {ports} }} counter drop
 }}
 chain wg {{
  type filter hook forward priority -35; policy accept;
  iifname "wg0" counter drop
  oifname "wg0" counter drop
 }}
}}
'''


def guard(block, wan, guest):
    exists = "table inet pvn_quota" in sp.check_output(["nft", "list", "tables"], text=True).splitlines()
    if exists == block:
        return
    if block:
        users = ["pvn-main", "pvn-proxy"] + (["pvn-guest"] if guest else [])
        ids = ", ".join(str(pwd.getpwnam(name).pw_uid) for name in users)
        sp.run(["nft", "-f", "-"], input=rules(wan, ids, guest), text=True, check=True)
    else:
        sp.run(["nft", "delete", "table", "inet", "pvn_quota"], check=True)


def save(path, data):
    with tempfile.NamedTemporaryFile("w", dir=BASE, delete=False) as f:
        json.dump(data, f)
        f.flush()
        os.fchmod(f.fileno(), 0o640)
        os.fsync(f.fileno())
    os.replace(f.name, path)


def main():
    os.umask(0o077)
    state = BASE / "usage.json"
    with (BASE / "lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        old = json.loads(state.read_text()) if state.exists() else {}
        wan = (CONF / "wan").read_text().strip()
        tx = int(Path("/sys/class/net", wan, "statistics/tx_bytes").read_text())
        new = compute(
            old,
            tx,
            Path("/proc/sys/kernel/random/boot_id").read_text().strip(),
            dt.datetime.now(dt.timezone.utc),
            int((CONF / "limit-bytes").read_text()),
        )
        if old and old["month"] != new["month"]:
            save(BASE / (old["month"] + ".json"), old)
        guard(new["blocked"], wan, (CONF / "guest").is_dir())
        save(state, new)
        if old.get("blocked") != new["blocked"]:
            print("quota blocked", new["blocked"])


if __name__ == "__main__":
    main()
