# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Run pid_rev on the 12 real PID2Graph OPEN100 sheets.
Run: python tests/open100.py <graphml folder> [step=6]
This dataset has no relief-device labels: for relief checks the test attaches one synthetic PSV to a pipe node.
Relief oracle: expected_state in tests/seeded.py. Isolation oracle: component merge written separately here.
"""
import collections
import copy
import importlib.util
import multiprocessing
import pathlib
import random
import sys
import time

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pid_rev import Net, compare
from pid_rev.graphml import read_graphml

spec = importlib.util.spec_from_file_location("seeded", ROOT / "tests/seeded.py")
seeded = importlib.util.module_from_spec(spec)
spec.loader.exec_module(seeded)
PIPE = lambda i: seeded.node(i, None, "PipeSegment", "pass")


def undirected(g):
    """Expand undirected pipes into both directions so expected_state (directed edges only) can read them."""
    return {**g, "edges": [{**e, "dir": True} for e in g["edges"]] + [{**e, "a": e["b"], "b": e["a"], "dir": True} for e in g["edges"]]}


def expected_isolation(g):
    """{equipment: (first manual valves, other items reached)} via union-find over non-blocking pipe clusters."""
    nodes = g["nodes"]
    parent = {i: i for i, n in nodes.items() if n["role"] in ("pass", "powered", "check")}

    def find(x):
        while parent[x] != x:
            x = parent[x]
        return x

    for e in g["edges"]:
        if e["a"] in parent and e["b"] in parent:
            parent[find(e["a"])] = find(e["b"])
    touching = collections.defaultdict(set)
    reached = {i: set() for i, n in nodes.items() if n["role"] == "equipment"}
    for e in g["edges"]:
        for a, b in ((e["a"], e["b"]), (e["b"], e["a"])):
            if a in parent and b not in parent:
                touching[find(a)].add(b)
    for e in g["edges"]:
        for a, b in ((e["a"], e["b"]), (e["b"], e["a"])):
            if a in reached:
                reached[a] |= touching[find(b)] if b in parent else {b}
    return {i: ({x for x in v if nodes[x]["role"] == "manual"},
                {x for x in v if nodes[x]["role"] in ("equipment", "boundary")} - {i})
            for i, v in reached.items()}


def worker(job):
    path, step = job
    name = pathlib.Path(path).stem
    t0 = time.time()
    rng = random.Random(name)
    counts, errors = collections.Counter(), collections.defaultdict(list)
    g0 = read_graphml(path)
    g = copy.deepcopy(g0)
    pipes = sorted(i for i, n in g["nodes"].items() if n["kind"] in ("connector", "crossing"))
    tap = rng.choice(pipes)  # seeded attachment point for the synthetic relief valve
    g["nodes"]["PSV"] = seeded.node("PSV", "PSV-ADDED", "relief_valve", "relief")
    g["edges"].append({"a": tap, "b": "PSV", "service": None, "ok": False, "dir": False})

    def snapshot(h, label):
        n = Net(h)
        iso = expected_isolation(h)
        undir = undirected(h)
        states = {}
        for t, i in n.tag.items():
            if n.n[i]["role"] != "equipment": continue
            for s, c in n.sides(i).items():
                got = n.relief(i, c)["state"]
                want = seeded.expected_state(undir, i, "discharge" if s == "unknown side" else s)
                states[t, s] = want
                counts["relief_checked"] += 1
                counts["relief_found"] += want != "none"
                if got != want:
                    errors["relief mismatch"].append((name, label, t, got, want))
            v, gaps, _ = n.isolation(i)
            gaps = {y for y in gaps if n.n[y]["role"] != "pass"}
            counts["isolation_checked"] += 1
            if (set(v), gaps) != iso[i]:
                errors["isolation mismatch"].append((name, label, t, sorted(set(v) ^ iso[i][0]), sorted(gaps ^ iso[i][1])))
        return states, iso

    old_states, old_iso = snapshot(g, "base")
    r = compare(g, g)
    if r["structure"] or r["relief"] or r["isolation"]:
        errors["self compare flagged"].append((name, r["structure"][:1], r["relief"][:1], r["isolation"][:1]))
    for v in range(6):  # redraw: rename untagged nodes, shuffle edges, flip directions, insert pipe nodes
        h = copy.deepcopy(g)
        shuffled = rng.sample(sorted(h["nodes"].items()), len(h["nodes"]))
        mapping = {i: i if n["tag"] else "z%d" % k for k, (i, n) in enumerate(shuffled)}
        h["nodes"] = {mapping[i]: {**n, "id": mapping[i]} for i, n in h["nodes"].items()}
        h["edges"] = [{**e, "a": mapping[e["b"]], "b": mapping[e["a"]]} if rng.random() < 0.5
                      else {**e, "a": mapping[e["a"]], "b": mapping[e["b"]]} for e in h["edges"]]
        rng.shuffle(h["edges"])
        for k in range(8):
            h = seeded.insert_node(h, rng.randrange(len(h["edges"])), PIPE("p%d" % k))
        r = compare(g, h)
        counts["redraws"] += 1
        if r["structure"] or r["relief"] or r["isolation"]:
            errors["redraw false alarm"].append((name, r["structure"][:2], r["relief"][:1], r["isolation"][:1]))

    def check_change(h, label, change):
        r = compare(g, h)
        new_states, new_iso = snapshot(h, label)
        reported_relief = {(q["tag"], q["side"]): q for q in r["relief"]}
        reported_iso = {q["tag"] for q in r["isolation"]}
        for k in old_states:
            q = reported_relief.get(k)
            counts["relief_changed"] += old_states[k] != new_states[k]
            if old_states[k] != new_states[k] and (not q or (q["old"], q["new"]) != (old_states[k], new_states[k])):
                errors["relief change misreported"].append((name, label, k, old_states[k], new_states[k], q))
            if old_states[k] == new_states[k] and q and q["old"] != q["new"]:
                errors["extra relief report"].append((name, label, k, q))
        for i in old_iso:
            changed = old_iso[i] != new_iso[i]
            counts["isolation_changed"] += changed
            if changed and i not in reported_iso:
                errors["isolation change missing"].append(
                    (name, label, i, sorted(old_iso[i][0] ^ new_iso[i][0]), sorted(old_iso[i][1] ^ new_iso[i][1])))
            if not changed and i in reported_iso:
                counts["isolation_extra"] += 1
        changes = [q["change"] for q in r["structure"]]
        if change not in changes:
            errors["valve change missing"].append((name, label, changes))
        elif changes != [change]:
            errors["extra structure change"].append((name, label, r["structure"][:4]))
        if any(q["sure"] for q in r["relief"] + r["isolation"]):
            errors["marked sure without direction"].append((name, label))

    for e in range(rng.randrange(step), len(g0["edges"]), step):
        h = seeded.insert_node(g, e, seeded.node("new", None, "gate_valve", "manual", bool(e % 2)))
        check_change(h, "insert %s~%s" % (g["edges"][e]["a"], g["edges"][e]["b"]), "untagged valve added")
        counts["inserted_valves"] += 1
    for i, n in g0["nodes"].items():
        if n["kind"] != "valve": continue
        h = copy.deepcopy(g)
        h["nodes"][i].update(PIPE(i))
        check_change(h, "remove " + i, "untagged valve removed")
        counts["removed_valves"] += 1
    return name, counts, dict(errors), time.time() - t0


if __name__ == "__main__":
    files = sorted(pathlib.Path(sys.argv[1]).glob("*.graphml"), key=lambda p: -p.stat().st_size)
    step = int(sys.argv[2]) if len(sys.argv) > 2 else 6
    if not files: sys.exit("no graphml files found")
    t0, total_counts, all_errors = time.time(), collections.Counter(), collections.defaultdict(list)
    with multiprocessing.Pool(4) as p:
        for name, c, e, dt in p.imap_unordered(worker, [(str(f), step) for f in files], 1):
            total_counts += c
            print("sheet %-3s %5.1f s  errors %d" % (name, dt, sum(map(len, e.values()))))
            for k, v in e.items():
                all_errors[k] += v
    print(len(files), "sheets", dict(total_counts))
    print("ERRORS %d, %.0f s" % (sum(map(len, all_errors.values())), time.time() - t0))
    for k, v in all_errors.items():
        print("  %s: %d" % (k, len(v)))
        for x in v[:3]:
            print("     ", str(x)[:420])
    sys.exit(bool(all_errors))
