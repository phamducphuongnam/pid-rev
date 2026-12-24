# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Random small plants, changed at random, checked against a second calculation that shares no code with pid_rev.
Run: python tests/random_plants.py [pairs=25000]

Relief paths and ways out: plain search three times, with every valve shut, with the closed ones shut, with none shut. Isolation: plain search.
Also: a redraw must stay silent, every changed state must be reported, marks must exist, urgent findings must be marked.
Not covered: flare headers and knockout drums on the way out (tests/test_findings.py has them). Written by another AI model than pid_rev,
from its rules; adapted since to the rule that a relief stream does not leave against the flow.
"""
import collections
import copy
import multiprocessing
import pathlib
import random
import sys
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1]))

from pid_rev import Net, compare
from pid_rev.graph import MACHINE, VESSEL
from pid_rev.report import lines

CLOSABLE = {"manual", "powered"}
ENDS = {"equipment", "boundary", "relief"}


def mk_node(nid, tag, kind, role, closed=False, ok=True):
    return {"id": nid, "tag": tag, "kind": kind, "role": role, "closed": closed, "ok": ok}


def mk_edge(a, b, service="proc", ok=True, d=True, line=None):
    return {"a": a, "b": b, "service": service, "ok": ok, "dir": d, "line": line}


# ---------- Separately written oracle ----------

def oracle_adj(g):
    adj = collections.defaultdict(list)
    for idx, e in enumerate(g["edges"]):
        d = e.get("dir", True)
        adj[e["a"]].append((idx, e["b"], True if d else None, e))
        adj[e["b"]].append((idx, e["a"], False if d else None, e))
    return adj


def oracle_sides(g, adj, nid):
    kind = g["nodes"][nid]["kind"]
    groups = collections.defaultdict(list)
    for entry in adj[nid]:
        _, _, fwd, e = entry
        if kind in VESSEL:
            s = ""
        elif kind in MACHINE:
            s = "unknown side" if fwd is None else ("discharge" if fwd else "suction")
        else:
            s = e.get("service") or ""
        groups[s].append(entry)
    return dict(groups)


def oracle_relief_state(g, adj, start, side, confirmed_only=False):
    nodes = g["nodes"]
    sides = oracle_sides(g, adj, start)
    conns = sides.get(side, [])

    def can_reach(blocked, allow_unconfirmed):
        q = collections.deque()
        visited = set()
        for eidx, nb, fwd, e in conns:
            if not allow_unconfirmed and not e["ok"]:
                continue
            if nb == start or nb in blocked:
                continue
            st = (nb, fwd, eidx)
            if st not in visited:
                visited.add(st)
                q.append((nb, fwd, eidx, e.get("service")))
        while q:
            cur, fwd, eidx, in_svc = q.popleft()
            cn = nodes[cur]
            r = cn["role"]
            if r == "relief":
                if fwd is not False and (allow_unconfirmed or cn["ok"]):
                    return True
                continue
            if r == "boundary":
                continue
            if not allow_unconfirmed and not cn["ok"]:
                continue
            for nidx, nb, out_fwd, e2 in adj[cur]:
                if nidx == eidx or nb == start or nb in blocked:
                    continue
                if not allow_unconfirmed and not e2["ok"]:
                    continue
                if r == "check":
                    if fwd is False or out_fwd is False:
                        continue
                elif r == "equipment":
                    k = cn["kind"]
                    if k not in VESSEL:
                        if k in MACHINE or in_svc is None or in_svc != e2.get("service"):
                            continue
                st = (nb, out_fwd, nidx)
                if st not in visited:
                    visited.add(st)
                    q.append((nb, out_fwd, nidx, e2.get("service")))
        return False

    closable = {i for i, n in nodes.items() if n["role"] in CLOSABLE}
    closed = {i for i in closable if nodes[i]["closed"]}
    allow_unc = not confirmed_only
    if can_reach(closable, allow_unc):
        return "open"
    if can_reach(closed, allow_unc):
        return "blockable"
    if can_reach(set(), allow_unc):
        return "closed"
    return "none"


def oracle_discharge_state(g, adj, dev):
    nodes = g["nodes"]
    deg = {i: len(adj[i]) for i in nodes}

    def can_reach(blocked):
        q = collections.deque()
        visited = set()
        for eidx, nb, fwd, e in adj[dev]:
            if fwd is False:
                continue
            if nb == dev or nb in blocked:
                continue
            st = (nb, fwd, eidx)
            if st not in visited:
                visited.add(st)
                q.append((nb, fwd, eidx))
        while q:
            cur, fwd, eidx = q.popleft()
            cn = nodes[cur]
            r = cn["role"]
            if r in ("equipment", "boundary") or (r == "pass" and deg[cur] < 2):
                if fwd is not False:
                    return True
                if r != "pass":
                    continue
            if r == "check" or r == "relief":
                if fwd is False:
                    continue
            for nidx, nb, out_fwd, e2 in adj[cur]:
                if nidx == eidx or nb == dev or nb in blocked:
                    continue
                if r in ("check", "relief") and out_fwd is False:
                    continue
                st = (nb, out_fwd, nidx)
                if st not in visited:
                    visited.add(st)
                    q.append((nb, out_fwd, nidx))
        return False

    closable = {i for i, n in nodes.items() if n["role"] in CLOSABLE}
    closed = {i for i in closable if nodes[i]["closed"]}
    if can_reach(closable):
        return "open"
    if can_reach(closed):
        return "blockable"
    if can_reach(set()):
        return "closed"
    return "none"


def oracle_isolation(g, adj, start):
    nodes = g["nodes"]
    deg = {i: len(adj[i]) for i in nodes}
    valves, gaps = set(), set()
    loose_count = 0
    seen = set()
    q = collections.deque(adj[start])
    while q:
        eidx, cur, _, _ = q.popleft()
        if cur == start or cur in seen:
            continue
        seen.add(cur)
        cn = nodes[cur]
        r = cn["role"]
        if r == "manual":
            valves.add(cur)
        elif r in ("equipment", "boundary"):
            gaps.add(cur)
        elif r == "pass" and deg[cur] < 2:
            gaps.add(cur)
            loose_count += 1
        elif r != "relief":
            for entry in adj[cur]:
                if entry[0] != eidx:
                    q.append(entry)
    return valves, gaps


def oracle_blind_count(g, valve_ids):
    return sum("blind" in g["nodes"][i]["kind"] for i in valve_ids)


# ---------- Random plant generator ----------

def random_plant(rng, idx):
    nodes = {}
    edges = []
    services = rng.choice([["proc"], ["proc", "cw"], ["proc", "cw", None]])
    n_eq = rng.randint(2, 5)
    eq_ids = []
    for k in range(n_eq):
        nid = f"E{k}"
        tag = f"EQ-{k}"
        kind = rng.choice(["vessel", "tank", "column", "centrifugal_pump", "heat_exchanger", "filter"])
        nodes[nid] = mk_node(nid, tag, kind, "equipment")
        eq_ids.append(nid)

    n_bnd = rng.randint(1, 2)
    bnd_ids = []
    for k in range(n_bnd):
        nid = f"B{k}"
        tag = f"FLARE-{k}"
        nodes[nid] = mk_node(nid, tag, "boundary", "boundary")
        bnd_ids.append(nid)

    n_psv = rng.randint(1, 3)
    psv_ids = []
    for k in range(n_psv):
        nid = f"R{k}"
        tagged = rng.random() < 0.8
        kind = rng.choice(["relief_valve", "rupture_disc"])
        ok = rng.random() < 0.95
        nodes[nid] = mk_node(nid, f"PSV-{k}" if tagged else None, kind, "relief", ok=ok)
        psv_ids.append(nid)

    n_pipe = rng.randint(1, 4)
    pipe_ids = []
    for k in range(n_pipe):
        nid = f"P{k}"
        nodes[nid] = mk_node(nid, None, "PipeSegment", "pass")
        pipe_ids.append(nid)

    n_valves = rng.randint(1, 5)
    valve_ids = []
    for k in range(n_valves):
        nid = f"V{k}"
        tagged = rng.random() < 0.6
        rchoice = rng.random()
        if rchoice < 0.45:
            kind, role = rng.choice(["gate_valve", "ball_valve", "globe_valve"]), "manual"
            tag = f"HV-{k}" if tagged else None
        elif rchoice < 0.60:
            kind, role = rng.choice(["blind", "spectacle_blind"]), "manual"
            tag = f"BL-{k}" if tagged else None
        elif rchoice < 0.82:
            kind, role = rng.choice(["control_valve", "on_off_valve", "motor_operated_valve"]), "powered"
            tag = f"FV-{k}" if tagged else None
        else:
            kind, role = "check_valve", "check"
            tag = f"CV-{k}" if tagged else None
        closed = rng.random() < 0.30 if role in CLOSABLE else False
        ok = rng.random() < 0.92
        nodes[nid] = mk_node(nid, tag, kind, role, closed=closed, ok=ok)
        valve_ids.append(nid)

    # Connect into a base graph with optional loops, bypasses, and branches
    all_nodes = eq_ids + bnd_ids + psv_ids + pipe_ids + valve_ids
    # Give each pipe/valve at least some connections, plus connect equipment to PSV/flare
    for k in range(len(all_nodes)):
        a = all_nodes[k]
        if a in bnd_ids:
            continue
        targets = [x for x in all_nodes if x != a]
        deg = rng.randint(1, 2)
        for b in rng.sample(targets, min(deg, len(targets))):
            svc = rng.choice(services)
            e_ok = rng.random() < 0.93
            d = True if e_ok else (rng.random() < 0.7)
            edges.append(mk_edge(a, b, service=svc, ok=e_ok, d=d))
    # Connect each PSV outlet toward a boundary sometimes
    for r in psv_ids:
        if rng.random() < 0.7:
            tgt = rng.choice(bnd_ids + pipe_ids)
            edges.append(mk_edge(r, tgt, service=rng.choice(services), ok=rng.random() < 0.95, d=True))
    return {"nodes": nodes, "edges": edges, "warnings": []}


def mutate_plant(rng, g):
    h = copy.deepcopy(g)
    nodes = h["nodes"]
    edges = h["edges"]
    op = rng.choice([
        "insert_manual_open", "insert_manual_closed", "insert_blind", "insert_powered_closed",
        "insert_check", "flip_valve", "remove_valve", "change_kind_blind_to_gate",
        "change_kind_relief_to_gate", "reverse_edge", "remove_edge", "add_edge",
        "add_relief_closed_out", "add_relief_blockable_out", "add_vessel_no_relief",
        "add_unconfirmed_bypass", "change_service", "change_node_ok", "change_edge_ok",
        "split_pipe", "insert_dup_untagged_valve", "cut_psv_outlet",
        "add_parallel_valve_same_key", "redraw_shuffle",
    ])
    valves = [i for i, n in nodes.items() if n["role"] in ("manual", "powered", "check")]
    reliefs = [i for i, n in nodes.items() if n["role"] == "relief"]
    eqs = [i for i, n in nodes.items() if n["role"] == "equipment"]

    if op in ("insert_manual_open", "insert_manual_closed", "insert_blind", "insert_powered_closed", "insert_check") and edges:
        e = edges.pop(rng.randrange(len(edges)))
        nid = f"NEW_{rng.randint(100, 9999)}"
        tagged = rng.random() < 0.4
        if op == "insert_manual_open":
            n = mk_node(nid, f"HV-N" if tagged else None, "gate_valve", "manual", False)
        elif op == "insert_manual_closed":
            n = mk_node(nid, f"HV-N" if tagged else None, "gate_valve", "manual", True)
        elif op == "insert_blind":
            n = mk_node(nid, f"BL-N" if tagged else None, "blind", "manual", True)
        elif op == "insert_powered_closed":
            n = mk_node(nid, f"FV-N" if tagged else None, "control_valve", "powered", True)
        else:
            n = mk_node(nid, f"CV-N" if tagged else None, "check_valve", "check", False)
        nodes[nid] = n
        edges.append({**e, "b": nid})
        edges.append({**e, "a": nid})
    elif op == "flip_valve" and valves:
        closable = [i for i in valves if nodes[i]["role"] in CLOSABLE]
        if closable:
            v = rng.choice(closable)
            nodes[v]["closed"] = not nodes[v]["closed"]
    elif op == "remove_valve" and valves:
        v = rng.choice(valves)
        inc = [e for e in edges if e["b"] == v]
        out = [e for e in edges if e["a"] == v]
        if len(inc) == 1 and len(out) == 1:
            del nodes[v]
            edges[:] = [e for e in edges if v not in (e["a"], e["b"])]
            edges.append({**inc[0], "b": out[0]["b"]})
        else:
            op = "remove_edge"
            if edges:
                edges.pop(rng.randrange(len(edges)))
    elif op == "change_kind_blind_to_gate":
        blinds = [i for i, n in nodes.items() if "blind" in n["kind"]]
        if blinds:
            b = rng.choice(blinds)
            nodes[b]["kind"] = "gate_valve"
    elif op == "change_kind_relief_to_gate" and reliefs:
        r = rng.choice(reliefs)
        nodes[r]["kind"] = "gate_valve"
        nodes[r]["role"] = "manual"
    elif op == "reverse_edge" and edges:
        e = rng.choice(edges)
        e["a"], e["b"] = e["b"], e["a"]
    elif op == "remove_edge" and edges:
        edges.pop(rng.randrange(len(edges)))
    elif op == "add_edge" and len(nodes) >= 2:
        a, b = rng.sample(list(nodes), 2)
        edges.append(mk_edge(a, b, service=rng.choice(["proc", "cw", None]), ok=rng.random() < 0.9, d=True))
    elif op == "add_relief_closed_out" and eqs:
        eq = rng.choice(eqs)
        bnds = [i for i, n in nodes.items() if n["role"] == "boundary"]
        if bnds:
            rid, vid = "RD_NEW", "HV_NEW"
            nodes[rid] = mk_node(rid, "PSV-NEW", "relief_valve", "relief")
            nodes[vid] = mk_node(vid, "HV-NEW", "gate_valve", "manual", closed=True)
            edges.append(mk_edge(eq, rid))
            edges.append(mk_edge(rid, vid))
            edges.append(mk_edge(vid, bnds[0]))
    elif op == "add_relief_blockable_out" and eqs:
        eq = rng.choice(eqs)
        bnds = [i for i, n in nodes.items() if n["role"] == "boundary"]
        if bnds:
            rid, vid = "RD_NEW", "HV_NEW"
            nodes[rid] = mk_node(rid, "PSV-NEW", "relief_valve", "relief")
            nodes[vid] = mk_node(vid, "HV-NEW", "gate_valve", "manual", closed=False)
            edges.append(mk_edge(eq, rid))
            edges.append(mk_edge(rid, vid))
            edges.append(mk_edge(vid, bnds[0]))
    elif op == "add_vessel_no_relief":
        nodes["V_NEW"] = mk_node("V_NEW", "V-NEW", "vessel", "equipment")
        if eqs:
            edges.append(mk_edge("V_NEW", eqs[0]))
    elif op == "add_unconfirmed_bypass" and eqs and reliefs:
        eq, r = rng.choice(eqs), rng.choice(reliefs)
        edges.append(mk_edge(eq, r, ok=False, d=True))
    elif op == "change_service" and edges:
        e = rng.choice(edges)
        e["service"] = rng.choice(["proc", "cw", "stm", None])
    elif op == "change_node_ok":
        nid = rng.choice(list(nodes))
        nodes[nid]["ok"] = not nodes[nid]["ok"]
    elif op == "change_edge_ok" and edges:
        e = rng.choice(edges)
        e["ok"] = not e["ok"]
    elif op == "split_pipe" and edges:
        e = edges.pop(rng.randrange(len(edges)))
        pid = f"SPLIT_{rng.randint(100, 9999)}"
        nodes[pid] = mk_node(pid, None, "PipeSegment", "pass")
        edges.append({**e, "b": pid})
        edges.append({**e, "a": pid})
    elif op == "insert_dup_untagged_valve" and valves:
        untagged = [i for i in valves if not nodes[i]["tag"] and nodes[i]["role"] in CLOSABLE]
        if untagged:
            v = rng.choice(untagged)
            inc = [e for e in edges if e["b"] == v]
            if inc:
                e = inc[0]
                nid = f"DUP_{rng.randint(100, 9999)}"
                nodes[nid] = mk_node(nid, None, nodes[v]["kind"], nodes[v]["role"], closed=not nodes[v]["closed"])
                edges.remove(e)
                edges.append({**e, "b": nid})
                edges.append({**e, "a": nid, "b": v})
    elif op == "cut_psv_outlet" and reliefs:
        r = rng.choice(reliefs)
        edges[:] = [e for e in edges if e["a"] != r]
    elif op == "add_parallel_valve_same_key" and edges:
        e = rng.choice(edges)
        nid = f"PAR_{rng.randint(100, 9999)}"
        nodes[nid] = mk_node(nid, None, "gate_valve", "manual", True)
        edges.append(mk_edge(e["a"], nid, service=e["service"]))
        edges.append(mk_edge(nid, e["b"], service=e["service"]))
    elif op == "redraw_shuffle":
        order = rng.sample(list(nodes), len(nodes))
        mapping = {i: (i if nodes[i]["tag"] else f"z_{k}") for k, i in enumerate(order)}
        h["nodes"] = {mapping[i]: {**nodes[i], "id": mapping[i]} for i in order}
        h["edges"] = [{**e, "a": mapping[e["a"]], "b": mapping[e["b"]]} for e in edges]
        rng.shuffle(h["edges"])
    return op, h


def check_marks_valid(r, g, h):
    bad = []
    for sec in ("relief", "discharge", "new_items", "isolation", "structure"):
        for item in r[sec]:
            m = item.get("marks") or {}
            for oid in m.get("old") or []:
                if oid not in g["nodes"]:
                    bad.append((sec, "old", oid))
            for nid in m.get("new") or []:
                if nid not in h["nodes"]:
                    bad.append((sec, "new", nid))
    return bad


def check(job):
    """(counts, {kind of error: [examples]}) for one block of random pairs"""
    seed, n_pairs = job
    rng = random.Random(seed)
    counts = collections.Counter()
    mismatches = collections.defaultdict(list)

    for idx in range(n_pairs):
        g = random_plant(rng, idx)
        op, h = mutate_plant(rng, g)
        counts["pairs"] += 1
        counts[f"op:{op}"] += 1
        try:
            r = compare(g, h)
        except Exception as exc:
            mismatches["crash"].append((idx, op, repr(exc)))
            continue

        bad_marks = check_marks_valid(r, g, h)
        if bad_marks:
            mismatches["invalid_marks"].append((idx, op, bad_marks[:3]))

        ga, ha = oracle_adj(g), oracle_adj(h)
        # Map tags directly (all equipment/tagged reliefs have unique tags in generated plants)
        gtag = {n["tag"]: i for i, n in g["nodes"].items() if n["tag"]}
        htag = {n["tag"]: i for i, n in h["nodes"].items() if n["tag"]}

        # 1. Relief state comparison (for shared equipment & shared sides)
        rep_relief = {(x["tag"], x["side"]): x for x in r["relief"]}
        for t, gi in gtag.items():
            if g["nodes"][gi]["role"] != "equipment" or t not in htag:
                continue
            hi = htag[t]
            gsides = oracle_sides(g, ga, gi)
            hsides = oracle_sides(h, ha, hi)
            for s in set(gsides) & set(hsides):
                os_ = oracle_relief_state(g, ga, gi, s)
                ns_ = oracle_relief_state(h, ha, hi, s)
                counts["relief_states"] += 1
                got = Net(g).relief(gi, Net(g).sides(gi)[s])["state"]
                got_h = Net(h).relief(hi, Net(h).sides(hi)[s])["state"]
                if got != os_ or got_h != ns_:
                    key = "relief_state_oracle_mismatch"
                    mismatches[key].append((idx, op, t, s, (os_, got), (ns_, got_h)))
                if ns_ == "closed":         # the closed valves that are named are the whole reason, and each one is part of it
                    net = Net(h)
                    way = net.relief(hi, net.sides(hi)[s])
                    first, also = next(v for v in way["valves"] if h["nodes"][v]["closed"]), net.also_closed(hi, net.sides(hi)[s], way)
                    counts["closed_ways_checked"] += 1
                    counts["also_closed"] += len(also)
                    k = {**h, "nodes": {i: {**n, "closed": n["closed"] and i in (first, *also)} for i, n in h["nodes"].items()}}
                    if oracle_relief_state(k, ha, hi, s) != "closed": mismatches["closed_valve_not_named"].append((idx, op, t, s, first, also))
                    for v in also:
                        k = {**h, "edges": [e for e in h["edges"] if not {e["a"], e["b"]} & ({first, *also} - {v})]}
                        if oracle_relief_state(k, oracle_adj(k), hi, s) == "none": mismatches["named_valve_leads_nowhere"].append((idx, op, t, s, v))
                if os_ != ns_:
                    counts["relief_changed"] += 1
                    x = rep_relief.get((t, s))
                    if not x or (x["old"], x["new"]) != (os_, ns_):
                        # Skip cases where side_pairs merged renamed side with lost side? Check if len(lost)>0
                        lost = set(gsides) - set(hsides)
                        extra = set(hsides) - set(gsides)
                        key = "relief_change_not_reported_exact"
                        mismatches[key].append((idx, op, t, s, os_, ns_, x, sorted(lost), sorted(extra)))

                # Check confirmed-only relief when state unchanged & unconfirmed bypass added
                os_c = oracle_relief_state(g, ga, gi, s, confirmed_only=True)
                ns_c = oracle_relief_state(h, ha, hi, s, confirmed_only=True)
                if os_ == ns_ and os_c != ns_c:
                    rank = {"open": 0, "blockable": 1, "closed": 2, "none": 3}
                    if rank[ns_c] > rank[os_c]:
                        counts["confirmed_relief_worsened_hidden"] += 1
                        x = rep_relief.get((t, s))
                        nc = [y for y in r["not_checked"] if y["tag"] == t and y["why"] == "unconfirmed_path"]
                        if not x and not nc:
                            key = "confirmed_relief_worsened_silent"
                            mismatches[key].append((idx, op, t, s, (os_, os_c), (ns_, ns_c)))

        # 2. Discharge state comparison (for shared tagged relief devices)
        rep_dis = {x["tag"]: x for x in r["discharge"]}
        for t, gi in gtag.items():
            if g["nodes"][gi]["role"] != "relief" or t not in htag:
                continue
            hi = htag[t]
            if h["nodes"][hi]["role"] != "relief":
                continue
            od = oracle_discharge_state(g, ga, gi)
            nd = oracle_discharge_state(h, ha, hi)
            counts["discharge_states"] += 1
            gd = Net(g).discharge(gi)["state"]
            hd = Net(h).discharge(hi)["state"]
            if gd != od or hd != nd:
                key = "discharge_state_oracle_mismatch"
                mismatches[key].append((idx, op, t, (od, gd), (nd, hd)))
            if od != nd:
                counts["discharge_changed"] += 1
                x = rep_dis.get(t)
                if not x or (x["old"], x["new"]) != (od, nd):
                    key = "discharge_change_not_reported"
                    mismatches[key].append((idx, op, t, od, nd, x))

        # 3. Isolation comparison (for shared equipment)
        rep_iso = {x["tag"]: x for x in r["isolation"]}
        for t, gi in gtag.items():
            if g["nodes"][gi]["role"] != "equipment" or t not in htag:
                continue
            hi = htag[t]
            ov, og = oracle_isolation(g, ga, gi)
            nv, ng = oracle_isolation(h, ha, hi)
            counts["isolation_checked"] += 1
            gv, gg, _ = Net(g).isolation(gi)
            hv, hg, _ = Net(h).isolation(hi)
            if set(gv) != ov or set(hv) != nv or set(gg) != og or set(hg) != ng:
                key = "isolation_oracle_mismatch"
                mismatches[key].append((idx, op, t, (sorted(ov), sorted(gv)), (sorted(nv), sorted(hv))))

            ob = oracle_blind_count(g, ov)
            nb = oracle_blind_count(h, nv)
            if nb < ob and not (set(ng) - set(og)) and not nv < ov:        # nv < ov: the blind is gone and nothing took its place
                # Blind count strictly decreased without opening a gap
                x = rep_iso.get(t)
                if not x or not x["worse"] or not x["blind_lost"]:
                    key = "isolation_blind_lost_silent"
                    mismatches[key].append((idx, op, t, ob, nb, x))

            # Check if a new gap appeared
            if len(ng) > len(og):
                x = rep_iso.get(t)
                if not x or not x["worse"]:
                    # Check if names are same (e.g., two PipeSegments or renumbered)
                    og_names = collections.Counter(g["nodes"][u]["tag"] or g["nodes"][u]["kind"] for u in og)
                    ng_names = collections.Counter(h["nodes"][u]["tag"] or h["nodes"][u]["kind"] for u in ng)
                    if ng_names - og_names:
                        key = "isolation_new_gap_not_worse"
                        mismatches[key].append((idx, op, t, list(og_names.items()), list(ng_names.items()), x))

        # 4. Pure redraw check
        if op == "redraw_shuffle":
            if any(r[k] for k in ("relief", "discharge", "new_items", "isolation", "structure")):
                key = "redraw_false_alarm"
                mismatches[key].append((idx, r["structure"][:3], r["relief"][:2], r["isolation"][:2]))

        # 5. Urgent flag / wording check (sample 1/5 + whenever special cases hit)
        if idx % 5 == 0 or op in ("add_vessel_no_relief", "add_unconfirmed_bypass", "add_relief_blockable_out"):
            for lang in ("en", "vi"):
                ls = lines(r, lang)
                for head, rows in ls:
                    for urg, txt in rows:
                        if "None" in txt:
                            key = f"wording_None_{lang}"
                            mismatches[key].append((idx, op, head, txt))
            for x in r["new_items"]:
                if x["new"] == "none":
                    counts["new_item_none"] += 1
                    urg_list = [u for _, rows in lines(r) for u, tx in rows if x["tag"] in tx and "new on the drawing" in tx]
                    if urg_list and not any(urg_list):
                        mismatches["new_item_none_no_bang"].append((idx, op, x))
            for x in r["relief"]:
                if x["worse"] and not any(u and x["tag"] in text for u, text in lines(r)[0][1]):
                    mismatches["worse_relief_not_marked"].append((idx, op, x))
    return counts, dict(mismatches)


def main(pairs=25000):
    t0, counts, errors = time.time(), collections.Counter(), collections.defaultdict(list)
    with multiprocessing.Pool(4) as pool:
        for c, e in pool.imap_unordered(check, [(20261224 + k, 500) for k in range(max(1, pairs // 500))]):
            counts += c
            for k, v in e.items(): errors[k] += v
    print({k: n for k, n in counts.items() if ":" not in k}, "%.0f s" % (time.time() - t0))
    for k, v in sorted(errors.items()): print(k, len(v), *(str(x)[:300] for x in v[:2]), sep="\n    ")
    print("ERRORS", sum(map(len, errors.values())))
    return bool(errors)


if __name__ == "__main__": sys.exit(main(*map(int, sys.argv[1:])))
