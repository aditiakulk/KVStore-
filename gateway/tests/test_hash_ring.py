from collections import Counter

from hash_ring import HashRing

KEYS = [f"key{i}" for i in range(10_000)]


def test_adding_a_node_only_moves_about_a_quarter_of_keys():
    ring = HashRing(["a", "b", "c"])
    before = {k: ring.get_node(k) for k in KEYS}
    ring.add_node("d")
    after = {k: ring.get_node(k) for k in KEYS}
    moved = [k for k in KEYS if before[k] != after[k]]
    assert 0.15 < len(moved) / len(KEYS) < 0.35  # hash % n would move ~75%
    assert all(after[k] == "d" for k in moved)  # nothing shuffles between old nodes


def test_keys_spread_across_all_nodes():
    ring = HashRing(["a", "b", "c"])
    counts = Counter(ring.get_node(k) for k in KEYS)
    assert all(0.2 < counts[n] / len(KEYS) < 0.5 for n in "abc")


def test_removing_a_node_sends_its_keys_to_the_replica():
    # this is why failover works: the next node on the ring already has the copy
    ring = HashRing(["a", "b", "c"])
    prefs = {k: ring.get_preference_list(k, 2) for k in KEYS}
    ring.remove_node("a")
    for k, (primary, replica) in prefs.items():
        assert ring.get_node(k) == (replica if primary == "a" else primary)


def test_preference_list_has_no_repeats():
    ring = HashRing(["a", "b", "c"])
    for k in KEYS[:500]:
        prefs = ring.get_preference_list(k, 3)
        assert sorted(prefs) == ["a", "b", "c"] and prefs[0] == ring.get_node(k)
    assert len(ring.get_preference_list("x", 10)) == 3
