import socket

import gateway


def put(client, key, value):
    r = client.put("/kv", json={"key": key, "value": value})
    assert r.status_code == 200
    return r.json()


def test_set_get_delete(client):
    put(client, "a", "hello world")
    assert client.get("/kv/a").json()["value"] == "hello world"
    assert client.delete("/kv/a").status_code == 200
    assert client.get("/kv/a").status_code == 404
    assert client.delete("/kv/a").status_code == 404


def test_every_key_lives_on_two_nodes(client):
    r = put(client, "a", "1")
    for node in [r["node"], *r["replicated_to"]]:
        assert gateway.send_command(node, "GET a") == "+1"
    assert len(r["replicated_to"]) == 1


def test_no_reads_lost_when_any_one_node_dies(client, cluster):
    keys = [f"k{i}" for i in range(200)]
    for k in keys:
        put(client, k, k)
    for dead in cluster.nodes:
        cluster.kill(dead)
        gateway.check_nodes()
        for k in keys:
            assert client.get(f"/kv/{k}").json()["value"] == k
        cluster.start(dead)  # comes back empty
        gateway.check_nodes()  # refills it


def test_quick_restart_still_gets_refilled(client, cluster):
    # dies and comes back before check_nodes ever sees it down
    node = put(client, "a", "1")["node"]
    cluster.kill(node)
    client.get("/kv/a")
    cluster.start(node)
    gateway.check_nodes()
    assert gateway.send_command(node, "GET a") == "+1"


def test_resync_refills_exactly_what_the_node_had(client, cluster):
    for i in range(300):
        put(client, f"k{i}", f"value {i}")
    node = cluster.nodes[0]
    before = sorted(gateway.dump(node))
    cluster.kill(node)
    cluster.start(node)
    assert gateway.dump(node) == []
    assert gateway.resync(node) == len(before)
    assert sorted(gateway.dump(node)) == before


def test_resync_never_overwrites_a_newer_value(client):
    node = put(client, "a", "old")["node"]
    gateway.send_command(node, "SET a new")
    gateway.resync(node)
    assert gateway.send_command(node, "GET a") == "+new"


def test_restarted_node_gets_its_copy_back(client, cluster):
    primary = put(client, "a", "1")["node"]
    cluster.kill(primary)
    assert client.get("/kv/a").json()["failover"] is True
    cluster.start(primary)  # comes back empty
    assert client.get("/kv/a").json()["repaired"] == [primary]
    assert gateway.send_command(primary, "GET a") == "+1"


def test_writes_still_work_when_the_primary_is_down(client, cluster):
    primary = put(client, "a", "old")["node"]
    cluster.kill(primary)
    assert put(client, "a", "new")["node"] != primary
    assert client.get("/kv/a").json()["value"] == "new"


def test_503_when_both_copies_are_down(client, cluster):
    r = put(client, "a", "1")
    for node in [r["node"], *r["replicated_to"]]:
        cluster.kill(node)
    assert client.get("/kv/a").status_code == 503


def test_cant_sneak_in_extra_commands(client):
    assert client.put("/kv", json={"key": "a", "value": "1\nSET b 2"}).status_code == 400
    assert client.put("/kv", json={"key": "a b", "value": "1"}).status_code == 400
    assert client.get("/kv/b").status_code == 404


def test_biggest_value_round_trips(client):
    value = "é" * gateway.MAX_VALUE
    put(client, "big", value)
    assert client.get("/kv/big").json()["value"] == value


def test_node_survives_clients_that_hang_up(client, cluster):
    host, port = cluster.nodes[0].split(":")
    for _ in range(20):
        s = socket.create_connection((host, int(port)))
        s.sendall(b"GET x\n" * 5000)
        s.close()
    assert cluster.procs[cluster.nodes[0]].poll() is None
    assert client.get("/health").json()["nodes"][0]["status"] == "up"
