#!/usr/bin/env python3
"""FreezeHost node launcher (no secrets in repo).

Egg variables used as a secret channel (this egg has no custom vars):
  GIT_ACCESS_TOKEN -> Cloudflare tunnel token
  GIT_USERNAME     -> Nezha client_secret
  PY_PACKAGES      -> vmess UUID
Keeps cloudflared + nezha-agent + xray alive, downloads binaries on first run.
"""
import os
import subprocess
import time
import shutil
import urllib.request
import zipfile

HOME = os.path.dirname(os.path.abspath(__file__))

UUID = (os.environ.get("PY_PACKAGES") or "").strip() or "3c9a71b4-6d52-4a18-9f3e-1b7d40c85ea2"

MIRRORS = ["", "https://ghfast.top/", "https://gh-proxy.com/"]
CF_URL = "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-amd64"
NZ_URL = "https://github.com/nezhahq/agent/releases/download/v1.7.2/nezha-agent_linux_amd64.zip"
XR_URL = "https://github.com/XTLS/Xray-core/releases/latest/download/Xray-linux-64.zip"

XRAY_CONF = """{
  "log": {"loglevel": "warning"},
  "inbounds": [{
    "listen": "0.0.0.0",
    "port": 8001,
    "protocol": "vmess",
    "settings": {"clients": [{"id": "%s"}]},
    "streamSettings": {"network": "ws", "wsSettings": {"path": "/vm"}}
  }],
  "outbounds": [{"protocol": "freedom"}]
}
""" % UUID

PROCS = {}

import signal


def _bye(signum, frame):
    log("RECEIVED SIGNAL %s at %s -> container is being stopped by the panel" % (signum, time.strftime("%Y-%m-%d %H:%M:%S")))
    raise SystemExit(0)


try:
    signal.signal(signal.SIGTERM, _bye)
    signal.signal(signal.SIGINT, _bye)
except Exception:
    pass


def rss_mb():
    try:
        with open("/proc/self/status") as f:
            for line in f:
                if line.startswith("VmRSS:"):
                    return int(line.split()[1]) // 1024
    except Exception:
        pass
    return -1


LOG_PATH = os.path.join(HOME, "launcher.log")


def log(msg):
    line = time.strftime('%Y-%m-%d %H:%M:%S') + ' ' + msg
    print(line, flush=True)
    try:
        with open(LOG_PATH, 'a', encoding='utf-8') as f:
            f.write(line + chr(10))
    except Exception:
        pass


def fetch(url, dest):
    last = None
    for m in MIRRORS:
        try:
            log("download " + (m + url)[:90])
            urllib.request.urlretrieve(m + url, dest)
            if os.path.getsize(dest) > 100000:
                return True
        except Exception as e:
            last = e
    log("download failed: %r" % (last,))
    return False


def need(path, minsize=100000):
    return not (os.path.exists(path) and os.path.getsize(path) >= minsize)


def spawn(name, cmd, env=None):
    out = open(os.path.join(HOME, name + ".out"), "ab")
    try:
        return subprocess.Popen(cmd, cwd=HOME, stdout=out, stderr=subprocess.STDOUT,
                                env=env or os.environ.copy())
    except Exception as e:
        log("%s spawn failed: %r" % (name, e))
        return None


def ensure(name, cmd, env=None):
    p = PROCS.get(name)
    if p is None or p.poll() is not None:
        np = spawn(name, cmd, env)
        if np is not None:
            PROCS[name] = np
            log("started %s pid=%s" % (name, np.pid))


def chmodx(p):
    try:
        os.chmod(p, 0o755)
    except Exception:
        pass


def ensure_cloudflared(dest):
    if need(dest, 1000000):
        if not fetch(CF_URL, dest):
            return False
        chmodx(dest)
    return True


def ensure_nezha(dest):
    if need(dest, 1000000):
        zp = os.path.join(HOME, "nz.zip")
        if not fetch(NZ_URL, zp):
            return False
        try:
            with zipfile.ZipFile(zp) as z:
                z.extractall(HOME)
            os.remove(zp)
        except Exception as e:
            log("nz unzip failed: %r" % (e,))
            return False
        if not os.path.exists(dest):
            for f in os.listdir(HOME):
                if f.startswith("nezha-agent"):
                    shutil.move(os.path.join(HOME, f), dest)
        chmodx(dest)
    return os.path.exists(dest)


try:
    with open(os.path.join(HOME, "tok")) as f:
        TOK = f.read().strip()
except Exception:
    TOK = ""

if not TOK:
    TOK = (os.environ.get("ACCESS_TOKEN") or os.environ.get("GIT_ACCESS_TOKEN") or "").strip()
    if TOK:
        try:
            with open(os.path.join(HOME, "tok"), "w") as f:
                f.write(TOK)
        except Exception:
            pass

NZ_CFG = os.path.join(HOME, "cfg.yaml")
if not os.path.exists(NZ_CFG):
    nz_secret = (os.environ.get("USERNAME") or os.environ.get("GIT_USERNAME") or "").strip()
    if nz_secret:
        try:
            with open(NZ_CFG, "w") as f:
                f.write(
                    "client_secret: %s\n"
                    "debug: true\n"
                    "disable_auto_update: true\n"
                    "disable_force_update: true\n"
                    "disable_command_execute: false\n"
                    "disable_nat: false\n"
                    "disable_send_query: false\n"
                    "gpu: false\n"
                    "insecure_tls: true\n"
                    "ip_report_period: 1800\n"
                    "report_delay: 4\n"
                    "server: bo88.eu.cc:8008\n"
                    "skip_connection_count: false\n"
                    "skip_procs_count: false\n"
                    "temperature: false\n"
                    "tls: false\n"
                    "uuid: 4f1d9c3b-8e27-4a55-b6d2-71c0f9a4e358\n" % nz_secret
                )
        except Exception:
            pass

START_TS = time.time()
log("=== freezehost launcher start home=%s token=%s nezha_cfg=%s uuid=%s pid=%s ===" % (
    HOME, "yes" if TOK else "no", os.path.exists(NZ_CFG), UUID, os.getpid()))

while True:
    if TOK and ensure_cloudflared(os.path.join(HOME, "cloudflared")):
        env = os.environ.copy()
        env["TUNNEL_TOKEN"] = TOK
        ensure("cloudflared", [os.path.join(HOME, "cloudflared"), "tunnel", "--no-autoupdate", "run"], env)

    if os.path.exists(NZ_CFG) and ensure_nezha(os.path.join(HOME, "nezha-agent")):
        ensure("nezha", [os.path.join(HOME, "nezha-agent"), "-c", NZ_CFG])

    xr_dir = os.path.join(HOME, "xr")
    xr = os.path.join(xr_dir, "xray")
    if need(xr, 1000000):
        os.makedirs(xr_dir, exist_ok=True)
        zp = os.path.join(HOME, "x.zip")
        if fetch(XR_URL, zp):
            try:
                with zipfile.ZipFile(zp) as z:
                    z.extractall(xr_dir)
                os.remove(zp)
                chmodx(xr)
            except Exception as e:
                log("xr unzip failed: %r" % (e,))
    if os.path.exists(xr):
        chmodx(xr)
        conf = os.path.join(xr_dir, "c.json")
        with open(conf, "w") as f:
            f.write(XRAY_CONF)
        ensure("xray", [xr, "run", "-c", conf])

    log("running fine rss=%sMB uptime=%ss procs=%s" % (
        rss_mb(), int(time.time() - START_TS), {k: (p.pid if p.poll() is None else "dead") for k, p in PROCS.items()}))
    time.sleep(30)
