# the public demo: runs 3 real kv_nodes next to the gateway and lets the
# dashboard kill and restart them. separate from gateway.py so a normal
# deployment doesn't have buttons for killing nodes.
#
#   uvicorn demo:app --port 8000

import os
import subprocess
import threading
import time
from pathlib import Path

from fastapi import HTTPException
from fastapi.staticfiles import StaticFiles

PORTS = [7071, 7072, 7073]
os.environ["KV_NODES"] = ",".join(f"127.0.0.1:{p}" for p in PORTS)

import gateway  # noqa: E402  has to come after KV_NODES is set

app = gateway.app
KV_NODE = os.environ.get("KV_NODE_BIN", "./kv_node")
RESTART_AFTER = 60  # so one visitor can't leave the demo broken for the next one

procs = {}
killed_at = {}
lock = threading.Lock()


def start(node: str):
    with lock:
        if node not in procs or procs[node].poll() is not None:
            procs[node] = subprocess.Popen([KV_NODE, node.split(":")[1]])
        killed_at.pop(node, None)


def restart_dead_nodes():
    while True:
        time.sleep(2)
        for node in gateway.NODES:
            if time.time() - killed_at.get(node, time.time()) > RESTART_AFTER or (
                node not in killed_at and procs[node].poll() is not None
            ):
                start(node)


for n in gateway.NODES:
    start(n)
threading.Thread(target=restart_dead_nodes, daemon=True).start()


@app.post("/demo/nodes/{node}/{action}")
def control(node: str, action: str):
    if node not in procs or action not in ("kill", "start"):
        raise HTTPException(status_code=404, detail="no such node or action")
    if action == "start":
        start(node)
    else:
        with lock:
            killed_at[node] = time.time()
            procs[node].kill()
            procs[node].wait()
            gateway.down.add(node)
    return {"node": node, "action": action}


# which nodes hold how many keys, so you can watch a restarted one fill back up
@app.get("/demo/keys")
def keys():
    counts = {}
    for node in gateway.NODES:
        try:
            counts[node] = len(gateway.dump(node))
        except OSError:
            counts[node] = None
    return counts


# loads a batch of keys, then reads every one of them back
@app.post("/demo/fill")
def fill():
    for i in range(200):
        gateway.set_key(gateway.SetRequest(key=f"demo{i}", value=f"value{i}"))
    return {"keys": 200}


@app.get("/demo/check")
def check():
    found = failover = 0
    start_time = time.perf_counter()
    for i in range(200):
        try:
            r = gateway.get_key(f"demo{i}")
        except HTTPException:
            continue
        found += r["value"] == f"value{i}"
        failover += r["failover"]
    ms = (time.perf_counter() - start_time) * 1000
    return {"total": 200, "found": found, "failover": failover, "ms_per_read": round(ms / 200, 2)}


# has to be last, it catches every path that's left
static = Path(os.environ.get("STATIC_DIR", "static"))
if static.is_dir():
    app.mount("/", StaticFiles(directory=static, html=True))
