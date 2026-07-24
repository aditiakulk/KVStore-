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

or run the whole thing with docker:
```
docker compose -f docker/docker-compose.yml up --build
```

## todo

- [x] single node, striped locks, TCP server
- [x] real consistent hashing in `gateway/hash_ring.py` (hash ring w/
      150 virtual nodes per real node). tested: adding a 4th node to a
      3-node ring moved 24.4% of keys (theory says 25%), and distribution
      across nodes isn't perfectly even even with 150+ vnodes (~5pts off
      33/33/33 in testing) — that's a real property of consistent
      hashing, not a bug, worth knowing if this comes up in interviews
- [x] replication — SET writes to primary + (REPLICATION_FACTOR - 1)
      next nodes on the ring (default RF=2). GET tries primary first,
      falls back to replicas if it's down. tested by killing the
      primary mid-run and confirming GET still returns the right value
      from the replica. best-effort only -- if a replica write fails
      after the primary succeeds, we don't retry/reconcile, just
      report which replicas got it. real read-repair / hinted handoff
      is more than this project needs but worth knowing it's the gap
- [x] benchmark the padding difference on real multi-core hardware --
      see "results" above. kv_node itself showed no difference (TCP/
      Python overhead dominates at this scale), isolated demo showed
      ~46x. both results are informative, wrote up why
- [ ] deploy the compose setup somewhere (EC2 free tier / fly.io)

## layout
```
kvstore/
├── server/
│   ├── src/                    C++ node -- striped hash table + TCP server
│   ├── false_sharing_demo.cpp  isolated cache-line contention demo
│   └── benchmark.py            load generator for kv_node
├── gateway/      FastAPI routing layer + consistent hash ring
├── frontend/     React dashboard
└── docker/       compose file for running the whole cluster
```
      nodes, so adding/removing a node doesn't reshuffle every key)
- [ ] replication — write to next node in the ring too, so one node
      dying doesn't lose data
- [ ] actually benchmark the padding difference on a real multi-core
      machine (tested this on a 1-core sandbox while building it, no
      difference showed up for obvious reasons — need real hardware).
      `perf stat -e cache-misses,cache-references` for a real number
      instead of just wall clock
- [ ] deploy the compose setup somewhere (EC2 free tier / fly.io)

## layout
```
kvstore/
├── server/       C++ node — striped hash table + TCP server
├── gateway/      FastAPI routing layer
├── frontend/     React dashboard
└── docker/       compose file for running the whole cluster
```
