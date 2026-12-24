# REST front door for the cluster. the hash ring picks which nodes own each
# key, then this forwards the request to them over raw TCP and translates the
# response back into JSON.

import os
import socket
import threading
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from hash_ring import HashRing


@asynccontextmanager
async def lifespan(app):
    threading.Thread(target=watch_nodes, daemon=True).start()
    yield


app = FastAPI(title="KV Store Gateway", lifespan=lifespan)

# wide open so the react dev server can call it from another port
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_methods=["*"],
    allow_headers=["*"],
)

MAX_KEY = 128
MAX_VALUE = 2048


# node list comes from KV_NODES env var: "host1:port1,host2:port2,..."
# defaults to one local node. compose file sets this to all 3.
NODES = [n.strip() for n in os.environ.get("KV_NODES", "127.0.0.1:7070").split(",")]
REPLICATION_FACTOR = min(int(os.environ.get("REPLICATION_FACTOR", "2")), len(NODES))
ring = HashRing(NODES)

# nodes that went down and still need their keys copied back
down = set()


def send_command(node: str, command: str) -> str:
    try:
        return talk_to(node, command)
    except OSError:
        # note it right away. watch_nodes only looks once a second, so it can miss
        # a node that dies and restarts quickly
        down.add(node)
        raise


def talk_to(node: str, command: str) -> str:
    host, port = node.rsplit(":", 1)
    with socket.create_connection((host, int(port)), timeout=2) as sock:
        sock.sendall((command + "\n").encode())
        # one recv isn't always the whole response, so read until the newline
        response = b""
        while not response.endswith(b"\n"):
            chunk = sock.recv(4096)
            if not chunk:
                raise ConnectionError(f"{node} closed the connection")
            response += chunk
        return response.decode().strip("\r\n")


def is_up(node: str) -> bool:
    host, port = node.rsplit(":", 1)
    try:
        socket.create_connection((host, int(port)), timeout=1).close()
        return True
    except OSError:
        return False


# everything a node has, as (key, value) pairs
def dump(node: str) -> list[list[str]]:
    host, port = node.rsplit(":", 1)
    with socket.create_connection((host, int(port)), timeout=5) as sock:
        sock.sendall(b"DUMP\n")
        pairs = []
        for line in sock.makefile("rb"):
            if line == b"+OK\n":
                return pairs
            pairs.append(line.decode().rstrip("\n").split(" ", 1))
    raise ConnectionError(f"{node} hung up in the middle of a dump")


# nodes only keep data in memory, so one that restarts comes back empty. this
# refills it from the others with every key it's supposed to have. without this,
# losing a second node later would lose the keys the first one never got back.
def resync(node: str) -> int:
    copied = set()
    for other in NODES:
        if other == node or not is_up(other):
            continue
        keys = [(k, v) for k, v in dump(other) if node in ring.get_preference_list(k, REPLICATION_FACTOR)]
        for key, value in keys:
            send_command(node, f"ADD {key} {value}")
            copied.add(key)
    return len(copied)


def check_nodes():
    for node in NODES:
        if not is_up(node):
            down.add(node)
        elif node in down:
            down.discard(node)
            try:
                resync(node)
            except OSError:
                down.add(node)  # something dropped partway through, try again next time


def watch_nodes():
    while True:
        check_nodes()
        time.sleep(1)


# the protocol splits on spaces and newlines, so a key or value with those in it
# could sneak in a second command
def check_key(key: str):
    if not key or len(key) > MAX_KEY or any(c.isspace() for c in key):
        raise HTTPException(status_code=400, detail=f"key has to be 1-{MAX_KEY} characters with no spaces")


def check_value(value: str):
    if len(value) > MAX_VALUE or any(c in value for c in "\r\n\0"):
        raise HTTPException(status_code=400, detail=f"value has to be one line, up to {MAX_VALUE} characters")


# sends to every node that owns the key. returns the ones that answered and
# skips the ones that are down
def send_to_owners(key: str, command: str) -> dict[str, str]:
    responses = {}
    for node in ring.get_preference_list(key, REPLICATION_FACTOR):
        try:
            responses[node] = send_command(node, command)
        except OSError:
            continue
    if not responses:
        raise HTTPException(status_code=503, detail="every node with this key is down")
    return responses


class SetRequest(BaseModel):
    key: str
    value: str


@app.get("/kv/{key}")
def get_key(key: str):
    check_key(key)
    owners = ring.get_preference_list(key, REPLICATION_FACTOR)
    missing = []
    answered = False
    for node in owners:
        try:
            response = send_command(node, f"GET {key}")
        except OSError:
            continue
        answered = True
        if response.startswith("+"):
            value = response[1:]
            # the primary restarted and hasn't been refilled yet, so do this key now
            for behind in missing:
                try:
                    send_command(behind, f"ADD {key} {value}")
                except OSError:
                    pass
            return {
                "key": key,
                "value": value,
                "node": node,
                "failover": node != owners[0],
                "repaired": missing,
            }
        missing.append(node)

    if not answered:
        raise HTTPException(status_code=503, detail="every node with this key is down")
    raise HTTPException(status_code=404, detail="Key not found")


@app.put("/kv")
def set_key(req: SetRequest):
    check_key(req.key)
    check_value(req.value)
    responses = send_to_owners(req.key, f"SET {req.key} {req.value}")
    saved = [node for node, response in responses.items() if response == "+OK"]
    if not saved:
        raise HTTPException(status_code=500, detail="no node saved the key")
    return {"key": req.key, "value": req.value, "node": saved[0], "replicated_to": saved[1:]}


@app.delete("/kv/{key}")
def delete_key(key: str):
    check_key(key)
    responses = send_to_owners(key, f"DEL {key}")
    if "+OK" not in responses.values():
        raise HTTPException(status_code=404, detail="Key not found")
    return {"key": key, "deleted": True}


@app.get("/health")
def health():
    results = [{"node": node, "status": "up" if is_up(node) else "down"} for node in NODES]
    return {"nodes": results, "replication_factor": REPLICATION_FACTOR}
