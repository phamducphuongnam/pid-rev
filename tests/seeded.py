# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Check pid_rev by seeding changes in two graphs and comparing against a second calculation.
Run: python tests/seeded.py [graph.json ...]
"""
import collections
import copy
import multiprocessing
import pathlib
import random
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pid_rev import Net, compare, load
from pid_rev.graph import MACHINE, VESSEL

errors, counts, rng = [], collections.Counter(), random.Random(55)


def node(i, tag, kind, role, closed=False):
    return {"id": i, "tag": tag, "kind": kind, "role": role, "closed": closed, "ok": True}


def edge(a, b, s="x"):
    return {"a": a, "b": b, "service": s, "ok": True}


def insert_node(g, e, n):
    """Return a copy of g with node n inserted in the middle of edge e."""
    h = copy.deepcopy(g)
    x = h["edges"].pop(e)
    h["nodes"][n["id"]] = n
    h["edges"] += [{**x, "b": n["id"]}, {**x, "a": n["id"]}]
    return h


def expected_state(g, i, side):
    """Independent relief-path check: expand (node, entry dir) to a fixed point after removing valves."""
    nodes, k, adj = g["nodes"], g["nodes"][i]["kind"], collections.defaultdict(list)
    for z, e in enumerate(g["edges"]):
        adj[e["a"]].append((z, e))
        adj[e["b"]].append((z, e))

    def side_of(e):
        if k in VESSEL: return ""
        if k in MACHINE: return "discharge" if e["a"] == i else "suction"
        return e["service"] or ""

    def reach(blocked):
        seen = {(e["b"], 1, n) if e["a"] == i else (e["a"], 0, n) for n, e in adj[i] if side_of(e) == side}
        seen = {x for x in seen if x[0] not in blocked and x[0] != i}
        front = seen
        while True:
            nxt = set()
            for x, fwd, n in front:
                m = nodes[x]; r = m["role"]
                if r in ("relief", "boundary"): continue
                for z, e in adj[x]:
                    if z == n: continue
                    out = e["a"] == x; y = e["b"] if out else e["a"]
                    if y in blocked or y == i or (r == "check" and not (fwd and out)): continue
                    s = g["edges"][n]["service"]
                    if r == "equipment" and m["kind"] not in VESSEL and (m["kind"] in MACHINE or s is None or s != e["service"]): continue
                    nxt.add((y, int(out), z))
            if nxt <= seen: return any(nodes[x]["role"] == "relief" and fwd for x, fwd, _ in seen)
            front = nxt - seen; seen = seen | nxt

    closable = {x for x, n in nodes.items() if n["role"] in ("manual", "powered")}
    if reach(closable): return "open"
    if reach({x for x in closable if nodes[x]["closed"]}): return "blockable"
    if reach(set()): return "closed"
    return "none"


def expected_exit(g, i):
    """Independent check of the way out of relief device i: grow the set of (node, entered along the arrow) after removing valves."""
    nodes = g["nodes"]
    degree = collections.Counter(x for e in g["edges"] for x in (e["a"], e["b"]))

    def out(blocked):
        seen, grew = {(e["b"], True, n) for n, e in enumerate(g["edges"]) if e["a"] == i and e["b"] not in blocked}, True
        while grew:
            grew = False
            for x, fwd, n in list(seen):
                r = nodes[x]["role"]
                if x == i or r in ("equipment", "boundary"): continue
                for z, e in enumerate(g["edges"]):
                    if z == n or x not in (e["a"], e["b"]): continue
                    on = e["a"] == x; y = e["b"] if on else e["a"]
                    if y in blocked or (r in ("check", "relief") and not (fwd and on)) or (y, on, z) in seen: continue
                    seen.add((y, on, z)); grew = True
        return any(x != i and (nodes[x]["role"] in ("equipment", "boundary") or (nodes[x]["role"] == "pass" and degree[x] < 2)) for x, _, _ in seen)

    closable = {x for x, n in nodes.items() if n["role"] in ("manual", "powered")}
    return "open" if out(closable) else "blockable" if out({x for x in closable if nodes[x]["closed"]}) else "closed" if out(set()) else "none"


def check_pair(name, g, h):
    """For every equipment side, match both revisions against expected_state and verify reporting."""
    r = compare(g, h)
    reported = {(x["tag"], x["side"]): x for x in r["relief"]}
    a, b = Net(g), Net(h)
    for t, i in a.tag.items():
        if a.n[i]["role"] != "equipment" or t not in b.tag: continue
        for s in set(a.sides(i)) & set(b.sides(b.tag[t])):
            old, new = expected_state(g, i, s), expected_state(h, b.tag[t], s)
            x = reported.get((t, s))
            counts["states"] += 1
            counts["changed"] += old != new
            if old != new and (not x or (x["old"], x["new"]) != (old, new)): errors.append((name, t, s, old, new, x))
            if old == new and x and x["old"] != x["new"]: errors.append((name, t, s, "extra report", x))
    exits = {x["tag"]: x for x in r["discharge"]}
    for t, i in a.tag.items():
        if a.n[i]["role"] != "relief" or t not in b.tag: continue
        old, new, x = expected_exit(g, i), expected_exit(h, b.tag[t]), exits.get(t)
        counts["exits"] += 1
        if old != new and (not x or (x["old"], x["new"]) != (old, new)): errors.append((name, t, "way out", old, new, x))
        if old == new and x and x["old"] != x["new"]: errors.append((name, t, "way out, extra report", x))
    return r


def silent(r): return not any(r[k] for k in ("structure", "relief", "discharge", "new_items", "isolation"))


def run_checks(name, g, step, part=0, total=1):
    r = compare(g, g)
    if not silent(r):
        errors.append((name, "self compare flagged", r["structure"][:2]))
    for v in range(4):  # redraw without process changes: must stay silent
        h = copy.deepcopy(g)
        shuffled = rng.sample(sorted(h["nodes"].items()), len(h["nodes"]))
        mapping = {i: i if n["tag"] else "z%d_%d" % (v, k) for k, (i, n) in enumerate(shuffled)}
        h["nodes"] = {mapping[i]: {**n, "id": mapping[i]} for i, n in h["nodes"].items()}
        h["edges"] = [{**e, "a": mapping[e["a"]], "b": mapping[e["b"]]} for e in h["edges"]]
        rng.shuffle(h["edges"])
        for k in range(6):
            h = insert_node(h, rng.randrange(len(h["edges"])), node("pipe%d" % k, None, "PipeSegment", "pass"))
        r = compare(g, h)
        counts["redraws"] += 1
        if not silent(r):
            errors.append((name, "redraw flagged", r["structure"][:3], r["relief"][:2], r["discharge"][:2], r["isolation"][:2]))
    for e in range(0, len(g["edges"]), step)[part::total]:  # insert a block valve on each pipe
        for closed in (False, True):
            r = check_pair(name + " insert valve", g, insert_node(g, e, node("new", None, "gate_valve", "manual", closed)))
            counts["inserted_valves"] += 1
            if [x["change"] for x in r["structure"]] != ["untagged valve added"]:
                errors.append((name, "insert valve", g["edges"][e], r["structure"]))
    for i, n in list(g["nodes"].items())[part::total]:  # remove each valve and rejoin the pipe
        incoming = [e for e in g["edges"] if e["b"] == i]
        outgoing = [e for e in g["edges"] if e["a"] == i]
        if n["role"] not in ("manual", "relief", "check") or len(incoming) != 1 or len(outgoing) > 1: continue
        h = copy.deepcopy(g)
        del h["nodes"][i]
        h["edges"] = [e for e in h["edges"] if i not in (e["a"], e["b"])]
        if outgoing: h["edges"].append({**incoming[0], "b": outgoing[0]["b"]})
        r = check_pair(name + " remove valve", g, h)
        counts["removed_" + n["role"]] += 1
        if not r["structure"]: errors.append((name, "removed valve missed", i))
        if n["role"] == "manual":  # removing a listed isolation valve must update or flag the item
            a = Net(g)
            reported_iso = {x["tag"] for x in r["isolation"]}
            for t, j in a.tag.items():
                if a.n[j]["role"] == "equipment" and i in a.isolation(j)[0] and t not in reported_iso:
                    errors.append((name, "removed isolation valve not flagged", i, t))


# Case modelled after Williams 2013: two reboilers share a column PSV; rev B adds block valves around each
W = {"nodes": {x[0]: node(*x) for x in [
    ("C", "C-1", "column", "equipment"),
    ("A", "E-1A", "heat_exchanger", "equipment"),
    ("B", "E-1B", "heat_exchanger", "equipment"),
    ("P", "PSV-1", "relief_valve", "relief"),
]}, "edges": [edge("C", "A"), edge("A", "C"), edge("C", "B"), edge("B", "C"), edge("C", "P")], "warnings": []}
W2 = insert_node(insert_node(W, 3, node("v2", None, "ball_valve", "manual", True)), 2, node("v1", None, "ball_valve", "manual", True))
r = check_pair("williams", W, W2)
if [(x["tag"], x["old"], x["new"], x["worse"]) for x in r["relief"]] != [("E-1B", "open", "closed", True)]:
    errors.append(("williams", r["relief"]))
X = copy.deepcopy(W)
X["edges"][4] = edge("P", "C")
r = check_pair("connected to PSV outlet", W, X)
if {x["new"] for x in r["relief"]} != {"none"}:
    errors.append(("PSV outlet", r["relief"]))


# A made-up unit where check valves decide relief paths and two relief devices share a flare header with a normally closed drain
FLARE = {"nodes": {x[0]: node(*x) for x in [
    ("T", "T-1", "tank", "equipment"), ("P", "P-1", "centrifugal_pump", "equipment"), ("V", "V-1", "vessel", "equipment"), ("X", "V-2", "vessel", "equipment"),
    ("c1", None, "check_valve", "check"), ("c2", None, "check_valve", "check"), ("m1", "HV-1", "gate_valve", "manual"), ("m2", None, "gate_valve", "manual", True),
    ("R", "PSV-1", "relief_valve", "relief"), ("S", "PSV-2", "relief_valve", "relief"), ("D", "RD-2", "rupture_disc", "relief"),
    ("h", None, "PipeSegment", "pass"), ("F", "FLARE", "boundary", "boundary"), ("W", "DRAIN", "boundary", "boundary"),
]}, "edges": [edge("T", "P"), edge("P", "c1"), edge("c1", "m1"), edge("m1", "V"), edge("V", "R"), edge("V", "c2"), edge("c2", "X"), edge("X", "D"), edge("D", "S"),
              edge("R", "h"), edge("S", "h"), edge("h", "F"), edge("h", "m2"), edge("m2", "W")], "warnings": []}
run_checks("flare header", FLARE, 1)


def worker(job):
    name, path, step, part, total = job
    errors.clear()
    counts.clear()
    run_checks(name, load(path), step, part, total)
    return list(errors), counts


if __name__ == "__main__":
    files = sys.argv[1:] or [str(ROOT / "examples/rev_a.json"), str(ROOT / "examples/rev_b.json")]
    jobs = [(pathlib.Path(t).stem, t, 1, k, 2) for t in files for k in range(2)]
    all_errors, total_counts = list(errors), collections.Counter(counts)
    with multiprocessing.Pool(4) as p:
        for e, c in p.imap(worker, jobs):
            all_errors += e
            total_counts += c
    print(dict(total_counts))
    print("ERRORS %d" % len(all_errors))
    for x in all_errors[:12]:
        print("  ", x)
    sys.exit(bool(all_errors))
