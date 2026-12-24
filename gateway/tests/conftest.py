# starts 3 real kv_nodes and kills/restarts them, so the failover tests aren't faking it

import os
import socket
import subprocess
import sys
import time
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "gateway"))


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Cluster:
    def __init__(self, binary, count=3):
        self.binary = binary
        self.nodes = [f"127.0.0.1:{free_port()}" for _ in range(count)]
        self.procs = {}
        for node in self.nodes:
            self.start(node)

    def start(self, node):
        port = int(node.split(":")[1])
        self.procs[node] = subprocess.Popen([self.binary, str(port)], stdout=subprocess.DEVNULL)
        for _ in range(100):
            try:
                socket.create_connection(("127.0.0.1", port), timeout=1).close()
                return
            except OSError:
                time.sleep(0.05)
        raise RuntimeError(f"{node} never started")

    def kill(self, node):
        self.procs[node].kill()
        self.procs[node].wait()


@pytest.fixture(scope="session")
def binary(tmp_path_factory):
    out = tmp_path_factory.mktemp("build") / "kv_node"
    cxx = os.environ.get("CXX", "c++")
    subprocess.run([cxx, "-std=c++17", "-O2", "-pthread", ROOT / "server/src/main.cpp", "-o", out], check=True)
    return out


@pytest.fixture
def cluster(binary):
    c = Cluster(binary)
    yield c
    for node in c.nodes:
        c.kill(node)


@pytest.fixture
def client(cluster, monkeypatch):
    from fastapi.testclient import TestClient

    import gateway
    from hash_ring import HashRing

    monkeypatch.setattr(gateway, "NODES", cluster.nodes)
    monkeypatch.setattr(gateway, "ring", HashRing(cluster.nodes))
    monkeypatch.setattr(gateway, "REPLICATION_FACTOR", 2)
    monkeypatch.setattr(gateway, "down", set())
    return TestClient(gateway.app)
