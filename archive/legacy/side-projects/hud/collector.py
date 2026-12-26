#!/usr/bin/env python3
"""aibox HUD collector: GET /api/stats -> JSON, GET / -> minimale HTML-Ansicht."""
import glob
import json
import os
import threading
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import psutil

PORT = int(os.getenv("HUD_PORT", "8765"))
SWAP = os.getenv("LLAMA_SWAP_URL", "http://127.0.0.1:8081")
DEV = f"/sys/class/drm/{os.getenv('HUD_GPU_CARD', 'card0')}/device"
INTERVAL = 1.0

_stats: dict = {}
_lock = threading.Lock()


def read_num(path: str) -> float | None:
    try:
        with open(path) as f:
            return float(f.read().strip())
    except (OSError, ValueError):
        return None


def hwmon(name: str) -> float | None:
    for p in glob.glob(f"{DEV}/hwmon/hwmon*/{name}"):
        return read_num(p)
    return None


def gpu() -> dict:
    used = read_num(f"{DEV}/mem_info_vram_used")
    total = read_num(f"{DEV}/mem_info_vram_total")
    temp = hwmon("temp1_input")
    power = hwmon("power1_average")
    ok = used is not None and total
    return {
        "busy": read_num(f"{DEV}/gpu_busy_percent"),
        "vram_used_gb": round(used / 2**30, 2) if used is not None else None,
        "vram_total_gb": round(total / 2**30, 2) if total else None,
        "vram_pct": round(100 * used / total, 1) if ok else None,
        "temp_c": round(temp / 1000, 1) if temp is not None else None,
        "power_w": round(power / 1e6, 1) if power is not None else None,
        "fan_rpm": hwmon("fan1_input"),
    }


def psi10() -> float | None:
    try:
        with open("/proc/pressure/cpu") as f:
            for part in f.readline().split():
                if part.startswith("avg10="):
                    return float(part[6:])
    except (OSError, ValueError):
        pass
    return None


def cpu() -> dict:
    return {
        "pct": psutil.cpu_percent(interval=None),
        "threads": os.cpu_count(),
        "load1": os.getloadavg()[0],
        "psi_some_avg10": psi10(),
        "mem_pct": psutil.virtual_memory().percent,
    }


def get_json(url: str, timeout: float = 1.0):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read())


def models() -> list | None:
    try:
        running = get_json(f"{SWAP}/running").get("running", [])
    except Exception:
        return None
    out = []
    for m in running:
        processing = n_ctx = None
        try:
            slots = get_json(m["proxy"].rstrip("/") + "/slots")
            processing = any(s.get("is_processing") for s in slots)
            n_ctx = slots[0].get("n_ctx") if slots else None
        except Exception:
            pass
        out.append({"name": m["model"], "state": m["state"], "ttl": m.get("ttl"),
                    "processing": processing, "n_ctx": n_ctx})
    return out


def refresh() -> None:
    s = {"ts": int(time.time()), "cpu": cpu(), "gpu": gpu(), "models": models()}
    with _lock:
        _stats.clear()
        _stats.update(s)


def sampler() -> None:
    while True:
        time.sleep(INTERVAL)
        try:
            refresh()
        except Exception:
            pass


PAGE = """<!doctype html><meta charset=utf-8>
<meta name=viewport content="width=device-width,initial-scale=1"><title>aibox</title>
<body style="font:16px ui-monospace,monospace;background:#1c2233;color:#e8ecf5;padding:1rem">
<pre id=o>...</pre>
<script>
const f=(v,u='')=>v==null?'-':v+u;
async function t(){try{
 const s=await (await fetch('/api/stats')).json();
 o.textContent=[
  `CPU  ${f(s.cpu.pct,'%')}  load ${f(s.cpu.load1)}  psi ${f(s.cpu.psi_some_avg10)}  mem ${f(s.cpu.mem_pct,'%')}`,
  `GPU  ${f(s.gpu.busy,'%')}  ${f(s.gpu.temp_c,'C')}  ${f(s.gpu.power_w,'W')}`,
  `VRAM ${f(s.gpu.vram_used_gb)}/${f(s.gpu.vram_total_gb)} GB (${f(s.gpu.vram_pct,'%')})`,
  ...(s.models||[]).map(m=>`${m.state==='ready'?(m.processing?'>':'.'):'?'} ${m.name}`)
 ].join('\\n')}catch(e){o.textContent='offline'}}
setInterval(t,2000);t();
</script>"""


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path.startswith("/api/stats"):
            with _lock:
                body = json.dumps(_stats).encode()
            ctype = "application/json"
        elif self.path in ("/", "/index.html"):
            body, ctype = PAGE.encode(), "text/html; charset=utf-8"
        else:
            self.send_error(404)
            return
        self.send_response(200)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


if __name__ == "__main__":
    psutil.cpu_percent(interval=None)
    time.sleep(0.2)
    refresh()
    threading.Thread(target=sampler, daemon=True).start()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
