# kv-store

A sharded, multi-threaded key-value store, built as three services:

```
React dashboard  --HTTP-->  FastAPI gateway  --TCP-->  C++ kv_node (x N)
```

- **server/** — the actual store. C++ TCP server backed by a hash table
  with striped locking (splits the map into N independently-locked
  chunks instead of one global lock, so threads on different chunks
  don't block each other).
- **gateway/** — FastAPI service that routes each key to the node that
  owns it via consistent hashing (`gateway/hash_ring.py`), and handles
  replication/failover across nodes.
- **frontend/** — React dashboard for running commands and watching
  which node handles each request.

## why

Wanted to build something that actually uses the computer architecture
background from my RISC-V/RTL work instead of keeping hardware and
software projects totally separate. The `STRIPE_PAD` flag in
`striped_hashmap.h` is the connection: padding each lock to a cache line
stops "false sharing" (two unrelated locks getting bounced between cores
because they happen to share a 64-byte line), which is the same
memory-hierarchy reasoning as cache design in a CPU, just applied to a
backend system instead.

## results

Ran two comparisons on an M-series MacBook Air (8 cores):

**kv_node itself (padded vs. unpadded stripes), through the actual
TCP protocol, 8 threads x 50k ops:**
```
padded:   34,067 ops/sec
unpadded: 34,319 ops/sec
```
Basically identical -- and that's expected, not a bug. Two reasons:
`std::shared_mutex` is already large enough that adjacent stripes
probably weren't sharing a cache line even unpadded, so there's nothing
for the padding to fix. More importantly, at ~34k ops/sec this
benchmark is bottlenecked on TCP round-trips and Python thread overhead,
not on anything happening inside the hash map -- the lock contention
this was supposed to measure never becomes the bottleneck at this
scale.

**isolated false-sharing demo** (`false_sharing_demo.cpp` -- 8 threads,
each hammering its own atomic counter, no network, no shared_mutex,
just raw cache-line contention), 200M increments/thread:
```
padded:   1.573s   (sizeof(Counter)=64)
unpadded: 72.130s  (sizeof(Counter)=8)
```
~46x slower unpadded. With no padding, 8 threads' 8-byte counters all
pack into one 64-byte cache line, so every increment from any thread
invalidates the line for all the others -- 8 cores end up fully
serialized instead of running in parallel. Padding each counter to its
own line lets all 8 cores actually work independently.

Take: false sharing is real and can be a 40x+ effect, but it only shows
up when the contended data is small and hot enough to matter. The
`kv_node` result is the more honest lesson here -- knowing *when* a
bottleneck is or isn't where you think it is matters as much as being
able to demonstrate the effect at all.

## running it

**node:**
```
cd server
g++ -std=c++17 -O2 -pthread src/main.cpp -o kv_node
./kv_node 7070 64
```

**gateway** (separate terminal):
```
cd gateway
pip install -r requirements.txt
KV_NODES="127.0.0.1:7070" uvicorn gateway:app --reload --port 8000
```

**frontend** (separate terminal):
```
cd frontend
npm install
npm run dev
```

or run the whole cluster with docker:
```
docker compose -f docker/docker-compose.yml up --build
```

**the demo** (3 nodes you can kill from the dashboard, all in one container):
```
docker build -t kvstore . && docker run -p 8000:8000 kvstore
```
then open http://localhost:8000. `render.yaml` deploys the same thing to
render.com.

**tests** (starts real nodes and kills them):
```
pip install -r gateway/requirements-dev.txt
pytest gateway/tests
```

## todo

- [x] single node, striped locks, TCP server
- [x] real consistent hashing in `gateway/hash_ring.py` (hash ring w/
      150 virtual nodes per real node). tested: adding a 4th node to a
      3-node ring moved 24.4% of keys (theory says 25%), and distribution
      across nodes isn't perfectly even even with 150+ vnodes (~5pts off
      33/33/33 in testing) — that's a real property of consistent
      hashing, not a bug, worth knowing if this comes up in interviews
- [x] replication — SET writes to every node that owns the key (default 2).
      GET tries the primary first and falls back to the replica if it's
      down. when a node comes back empty, the gateway copies its keys back
      from the others. `server/failover_bench.py` measures all of this
- [ ] versions on values. if a node is cut off but doesn't restart, it can
      come back with old values and the gateway can't tell which copy is
      newer. a delete during a resync has the same problem
- [x] benchmark the padding difference on real multi-core hardware --
      see "results" above. kv_node itself showed no difference (TCP/
      Python overhead dominates at this scale), isolated demo showed
      ~46x. both results are informative, wrote up why
- [x] one-container demo that can be deployed (`Dockerfile`, `render.yaml`)

## layout
```
kvstore/
├── server/
│   ├── src/                    C++ node -- striped hash table + TCP server
│   ├── false_sharing_demo.cpp  isolated cache-line contention demo
│   ├── benchmark.py            load generator for kv_node
│   └── failover_bench.py       kills nodes and counts lost reads
├── gateway/      FastAPI routing layer + consistent hash ring, demo.py runs the demo
├── frontend/     React dashboard
└── docker/       compose file for running the whole cluster
```
