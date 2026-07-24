import socket
import sys
import threading
import time


def connect_with_retry(host, port, attempts=10, delay=0.3):
    last_err = None
    for _ in range(attempts):
        try:
            return socket.create_connection((host, port), timeout=2)
        except OSError as e:
            last_err = e
            time.sleep(delay)
    raise ConnectionError(f"couldn't connect to {host}:{port} after {attempts} tries: {last_err}")


def worker(host, port, ops, key_prefix, results, idx, errors):
    try:
        sock = connect_with_retry(host, port)
    except ConnectionError as e:
        errors.append(e)
        return
    start = time.perf_counter()
    for i in range(ops):
        key = f"{key_prefix}{i % 100}"
        sock.sendall(f"SET {key} v{i}\n".encode())
        sock.recv(64)
        sock.sendall(f"GET {key}\n".encode())
        sock.recv(64)
    elapsed = time.perf_counter() - start
    results[idx] = elapsed
    sock.close()


def main():
    host = sys.argv[1] if len(sys.argv) > 1 else "127.0.0.1"
    port = int(sys.argv[2]) if len(sys.argv) > 2 else 7070
    num_threads = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    ops_per_thread = int(sys.argv[4]) if len(sys.argv) > 4 else 5000

    results = [0.0] * num_threads
    errors = []
    threads = [
        threading.Thread(target=worker, args=(host, port, ops_per_thread, f"t{i}_", results, i, errors))
        for i in range(num_threads)
    ]

    overall_start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    overall_elapsed = time.perf_counter() - overall_start

    if errors:
        print(f"FAILED: {len(errors)}/{num_threads} threads couldn't connect. is the server running?")
        print(f"first error: {errors[0]}")
        sys.exit(1)

    total_ops = num_threads * ops_per_thread * 2
    print(f"threads={num_threads} ops_per_thread={ops_per_thread} total_ops={total_ops}")
    print(f"wall_time={overall_elapsed:.3f}s")
    print(f"throughput={total_ops / overall_elapsed:,.0f} ops/sec")


if __name__ == "__main__":
    main()    num_threads = int(sys.argv[3]) if len(sys.argv) > 3 else 8
    ops_per_thread = int(sys.argv[4]) if len(sys.argv) > 4 else 5000

    results = [0.0] * num_threads
    threads = [
        threading.Thread(target=worker, args=(host, port, ops_per_thread, f"t{i}_", results, i))
        for i in range(num_threads)
    ]

    overall_start = time.perf_counter()
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    overall_elapsed = time.perf_counter() - overall_start

    total_ops = num_threads * ops_per_thread * 2  # SET + GET each iteration
    print(f"threads={num_threads} ops_per_thread={ops_per_thread} total_ops={total_ops}")
    print(f"wall_time={overall_elapsed:.3f}s")
    print(f"throughput={total_ops / overall_elapsed:,.0f} ops/sec")


if __name__ == "__main__":
    main()
