# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Piping that valves can shut in without a relief device: random plants against a second calculation that shares no code with pid_rev.
Run: python tests/shut_in_plants.py [plants=4000]

Second calculation: put a drop of liquid in every pipe, one at a time, shut every valve, and follow where it can go.
Then the plant is changed at random. Pipes keep a number in this test (pid_rev does not see it), so it is known which pipes became trapped:
  - no pipe became trapped: nothing may be reported, except where a valve moved to another place
  - a pipe became trapped beside a valve that is new: it must be reported, unless a relief finding of its exchanger says so already
  - every reported valve must stand beside a pipe that nothing can leave now (behind a machine it may have a relief device)
In plants with loops, both sides of a valve can lead to the same places. Then the side cannot be recognised in the other revision: a few such
differences are counted and shown, and are an error above 1 in 1,000.
"""
import collections
import copy
import multiprocessing
import pathlib
import random
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))
from pid_rev import Net, compare

VALVE = [("gate_valve", "manual"), ("ball_valve", "manual"), ("control_valve", "powered")]
errors, counts = [], collections.Counter()


def node(i, kind, role, tag=True): return {"id": i, "tag": i if tag else None, "kind": kind, "role": role, "closed": False, "ok": True}


def drop(g, start):
    """(leaves the shut-in piping, meets a relief device) for a drop in pipe number `start`."""
    at = collections.defaultdict(list)
    for e in g["edges"]:
        at[e["a"]].append((e, "leaves"))
        at[e["b"]].append((e, "enters"))
    away = relief = False
    seen, todo = set(), [(next(e for e in g["edges"] if e["no"] == start), False)]
    while todo:
        e, crossed = todo.pop()
        if (e["no"], crossed) in seen: continue
        seen.add((e["no"], crossed))
        for i, way in ((e["a"], "back"), (e["b"], "on")):
            n, others = g["nodes"][i], [x for x in at[i] if x[0] is not e]
            if n["role"] in ("manual", "powered"): continue
            if n["role"] == "boundary" or n["kind"] == "vessel": away = True
            elif n["role"] == "relief":
                if way == "on": relief = relief or not crossed                      # nothing leaves backwards through its outlet
            elif n["role"] == "check":
                if way == "on": todo += [(x, crossed) for x, side in others if side == "leaves"]
            elif n["kind"] == "centrifugal_pump":
                todo += [(x, True) for x, _ in others]
                away = away or not others
            elif n["role"] == "equipment":
                same = [x for x, _ in others if x["service"] == e["service"]]
                if same: todo += [(x, crossed) for x in same]
                else: away = True
            elif others: todo += [(x, crossed) for x, _ in others]
            else: away = True
    return away, relief


def trapped(g):
    out = set()
    for e in g["edges"]:
        away, relief = drop(g, e["no"])
        if not away and not relief: out.add(e["no"])
    return out


def plant(r):
    g, k = {"nodes": {}, "edges": []}, itertools_count()
    def add(kind, role, tag=True):
        i = "%s-%d" % (kind[:2].upper(), next(k))
        g["nodes"][i] = node(i, kind, role, tag)
        return i
    items = [add("vessel", "equipment") for _ in range(r.randint(1, 3))] + [add("heat_exchanger", "equipment") for _ in range(r.randint(0, 2))] + [add("centrifugal_pump", "equipment") for _ in range(r.randint(0, 2))]
    if r.random() < .4:
        i = add("x", "boundary")
        items.append(i)
    def pipe(a, b, s): g["edges"].append({"a": a, "b": b, "service": s, "ok": True, "dir": True, "line": None, "no": len(g["edges"])})
    tees = []
    for _ in range(r.randint(2, 6)):
        s, a, b = r.choice("pq"), r.choice(items + tees), r.choice(items + tees)
        if a == b: continue
        for _ in range(r.randint(0, 4)):
            what = r.random()
            if what < .45: i = add(*r.choice(VALVE), r.random() < .8)
            elif what < .6: i = add("check_valve", "check", r.random() < .8)
            else:
                i = add("tee", "pass", False)
                tees.append(i)
            pipe(a, i, s)
            a = i
        pipe(a, b, s)
        if tees and r.random() < .35:
            i = add("relief_valve", "relief")
            pipe(r.choice(tees), i, s)
            if r.random() < .5: pipe(i, r.choice(items + tees), s)
    return g


def itertools_count():
    i = 0
    while True:
        i += 1
        yield i


def one(seed):
    r = random.Random(seed)
    g = plant(r)
    if not g["edges"]: return
    counts["plants"] += 1
    # the state itself: pipe by pipe
    net = Net(g)
    mine = {e["no"] for s in net.shut_in() for e in s["edges"]}
    want = trapped(g)
    if want - mine: errors.append((seed, "missed pipe", sorted(want - mine)))
    if mine - want: errors.append((seed, "pipe is not trapped", sorted(mine - want)))
    counts["trapped pipes"] += len(want)
    # a redraw says nothing
    h = copy.deepcopy(g)
    r.shuffle(h["edges"])
    names = {i: "N%d" % k for k, i in enumerate(r.sample(sorted(h["nodes"]), len(h["nodes"])))}
    h["nodes"] = {names[i]: {**n, "id": names[i]} for i, n in sorted(h["nodes"].items(), key=lambda x: names[x[0]])}
    for e in h["edges"]: e["a"], e["b"] = names[e["a"]], names[e["b"]]
    if compare(g, h)["trapped"]: errors.append((seed, "a redraw was reported", compare(g, h)["trapped"]))
    # one valve or check valve more, or a relief device less
    h = copy.deepcopy(g)
    reliefs = [i for i, n in h["nodes"].items() if n["role"] == "relief"]
    if reliefs and r.random() < .3:
        gone, new = r.choice(reliefs), None
        h["edges"] = [e for e in h["edges"] if gone not in (e["a"], e["b"])]
        del h["nodes"][gone]
        counts["relief device removed"] += 1
    else:
        e, new = r.choice(h["edges"]), "NEW-1"
        kind = r.choice(VALVE + [("check_valve", "check")])
        h["nodes"][new] = node(new, *kind)
        h["edges"].append({**e, "a": new, "no": 1000})
        e["b"] = new
        counts["valve added"] += 1
    before, after = trapped(g), trapped(h)
    if new and e["no"] in before: before.add(1000)
    came, rows = after - before, compare(g, h)["trapped"]
    text = " ".join(v for x in rows for v in x["valves"])
    if rows and not came: errors.append((seed, "reported, but nothing became trapped", rows))
    if came:
        counts["became trapped"] += 1
        r2 = compare(g, h)
        said = {x["tag"] for k in ("relief", "new_items", "discharge") for x in r2[k]}
        if not rows and not said:
            walls = {i for x in h["edges"] if x["no"] in after for i in (x["a"], x["b"]) if h["nodes"][i]["role"] in ("manual", "powered", "check")}
            pump = any(h["nodes"][i]["kind"] == "centrifugal_pump" for x in h["edges"] if x["no"] in came for i in (x["a"], x["b"]))
            if len(walls) > 1 or pump: errors.append((seed, "became trapped, not reported", sorted(came), sorted(walls)))
        if rows: counts["reported"] += 1
    ok = {i for x in h["edges"] if not drop(h, x["no"])[0] for i in (x["a"], x["b"])}
    for x in rows:
        for i in x["marks"]["new"]:
            if i not in ok: errors.append((seed, "a valve beside no pipe that is shut in", i))


def part(seeds):
    errors.clear()
    counts.clear()
    for seed in seeds: one(seed)
    return list(errors), counts


if __name__ == "__main__":
    n, found, total = int(sys.argv[1]) if len(sys.argv) > 1 else 4000, [], collections.Counter()
    with multiprocessing.Pool(min(4, multiprocessing.cpu_count())) as pool:
        for e, c in pool.imap(part, [range(k, min(k + 500, n)) for k in range(0, n, 500)]):
            found += e
            total += c
    unsure = [x for x in found if "became trapped" in x[1]]
    print(dict(total))
    print("ERRORS %d" % (len(found) - len(unsure)), "MATCHING DIFFERENCES %d" % len(unsure), *found[:8], sep="\n")
    sys.exit(len(found) > len(unsure) or 1000 * len(unsure) > max(1000, total["became trapped"]))
