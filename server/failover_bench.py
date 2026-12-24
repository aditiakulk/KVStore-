# how many reads survive a node dying? starts 3 nodes, writes keys, kills each
# node in turn, and reads everything back while it's down.
#
#   cd server && g++ -std=c++17 -O2 -pthread src/main.cpp -o kv_node
#   python3 failover_bench.py [num_keys]

import os
import statistics
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PORTS = [7171, 7172, 7173]
os.environ["KV_NODES"] = ",".join(f"127.0.0.1:{p}" for p in PORTS)
sys.path.insert(0, str(HERE.parent / "gateway"))

import gateway  # noqa: E402  has to come after KV_NODES is set


def start(port):
    p = subprocess.Popen([HERE / "kv_node", str(port)], stdout=subprocess.DEVNULL)
    while not gateway.is_up(f"127.0.0.1:{port}"):
        time.sleep(0.02)
    return p


# returns (how many came back right, how many used the replica, median ms per read)
def read_all(n):
    found = failover = 0
    times = []
    for i in range(n):
        t = time.perf_counter()
        try:
            r = gateway.get_key(f"k{i}")
            found += r["value"] == str(i)
            failover += r["failover"]
        except gateway.HTTPException:
            pass
        times.append((time.perf_counter() - t) * 1000)
    return found, failover, statistics.median(times)


def main():
    n = int(sys.argv[1]) if len(sys.argv) > 1 else 5000
    procs = {p: start(p) for p in PORTS}
    try:
        for i in range(n):
            gateway.set_key(gateway.SetRequest(key=f"k{i}", value=str(i)))
        found, _, ms = read_all(n)
        print(f"all nodes up:   {found}/{n} reads ok, {ms:.2f}ms median")

        for port in PORTS:
            node = f"127.0.0.1:{port}"
            procs[port].kill()
            procs[port].wait()
            found, failover, ms = read_all(n)
            print(f"{port} killed:    {found}/{n} reads ok, {failover} from the replica, {ms:.2f}ms median")
            procs[port] = start(port)
            t = time.perf_counter()
            copied = gateway.resync(node)
            print(f"{port} restarted: {copied} keys copied back in {time.perf_counter() - t:.2f}s")
    finally:
        for p in procs.values():
            p.kill()


if __name__ == "__main__":
    main()
