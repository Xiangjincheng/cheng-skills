#!/usr/bin/env python3
"""Offline regression test. Generates and deletes its own dummy keys."""

import datetime as dt
import importlib.util
import subprocess as sp
import sys
import tempfile
from pathlib import Path
from unittest.mock import patch

from verify import check, verify

base = Path(__file__).resolve().parents[1]


def module(name, path):
    spec = importlib.util.spec_from_file_location(name, base / path)
    obj = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(obj)
    return obj


def main():
    meter = module("meter", "assets/host/meter.py")
    reader = module("reader", "assets/desktop/reader.py")
    t = dt.datetime(2026, 12, 31, 23, 59, tzinfo=dt.timezone.utc)
    a = meter.compute({}, 91, "a", t, 100)
    b = meter.compute(a, 100, "a", t, 100)
    c = meter.compute(b, 5, "b", t, 100)
    d = meter.compute(c, 8, "b", t + dt.timedelta(minutes=1), 100)
    check(a["remaining"] == 9 and b["blocked"] and c["used"] == 105 and c["blocked"], "limit or reboot")
    check(d["used"] == d["today"] == 3 and not d["blocked"], "month rollover")
    check("8443" not in meter.rules("eth0", "1, 2", False), "guest optional")
    check("剩余" in reader.dashboard(d), "dashboard")
    with tempfile.TemporaryDirectory() as temp:
        tmp = Path(temp)
        host = tmp / "host"
        sp.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", host], check=True)
        for mode in ("owner", "guest"):
            dest = tmp / mode
            cmd = [
                sys.executable,
                base / "scripts/build.py",
                "--server",
                "192.0.2.10",
                "--wan",
                "eth0",
                "--host-key",
                tmp / "host.pub",
                "--out",
                dest,
                "--limit-gib",
                "40",
                "--local-domain",
                "office.test",
                "--bypass",
                "192.0.2.24/32",
            ]
            if mode == "guest":
                cmd += ["--guest"]
            sp.run(cmd, check=True, stdout=sp.DEVNULL)
            verify(dest)
            check(sp.run(cmd, capture_output=True).returncode != 0, "overwrite refusal")
            check(("office.test" in (dest / "desktop/personal.yaml").read_text()), "internal DNS")
            if mode == "guest":
                check("office.test" not in (dest / "guest/clash.yaml").read_text(), "guest privacy")
        with patch.object(reader, "cache", tmp / "cache.json"):
            reader.save(d)
            check(reader.read() == d, "reader cache")
        with patch.object(meter, "BASE", tmp):
            meter.save(tmp / "state.json", d)
            check((tmp / "state.json").stat().st_mode & 0o777 == 0o640, "meter permissions")
    print("OK: separate roles, overwrite refusal, reboot, quota, UTC rollover, local cache")


if __name__ == "__main__":
    main()
