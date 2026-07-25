# Start the C++ node on localhost and then gateway on the node that the platform will assign.
set -e

./kv_node 7070 64 &

sleep 1

export KV_NODES="127.0.0.1:7070"
exec python3 -m uvicorn gateway:app --host 0.0.0.0 --port "${PORT:-8000}"
