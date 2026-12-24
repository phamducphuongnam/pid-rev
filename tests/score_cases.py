# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Score pid_rev against a case set with externally written answers.
Run: python tests/score_cases.py <cases.json>
"""
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pid_rev.compare import Net, compare
from pid_rev.graph import VESSEL, role

EQ = VESSEL | {"centrifugal_pump", "compressor", "heat_exchanger", "filter"}


def build_graph(r):
    nodes = {
        i["id"]: {
            "id": i["id"],
            "tag": i["tag"],
            "kind": i["kind"],
            "role": "equipment" if i["kind"] in EQ else "boundary" if i["kind"] == "boundary" else role(i["kind"]),
            "closed": i.get("normal_position") == "closed",
            "ok": True,
        }
        for i in r["items"]
    }
    edges = [
        {"a": a, "b": b, "service": line["service"], "ok": True}
        for line in r["lines"]
        for a, b in zip(line["path"], line["path"][1:])
    ]
    return {"nodes": nodes, "warnings": [], "edges": edges}


def score_case(c):
    """Return mismatches between expected answers and tool output."""
    ga, gb = build_graph(c["old"]), build_graph(c["new"])
    a, b, r = Net(ga), Net(gb), compare(ga, gb)
    mismatches = []
    reported_relief = {(x["tag"], x["side"]): x for x in r["relief"]}
    reported_iso = {x["tag"] for x in r["isolation"]}
    expected_keys = set()
    for e in c["expect"]:
        k = (e["tag"], e["side"])
        expected_keys.add(k)
        i, j = a.tag.get(e["tag"]), b.tag.get(e["tag"])
        if i is None or j is None:
            mismatches.append((k, "missing tag in one revision"))
            continue
        sa, sb = a.sides(i).get(e["side"]), b.sides(j).get(e["side"])
        if not sa or not sb:
            mismatches.append((k, "missing side in one revision"))
            continue
        got = (a.relief(i, sa)["state"], b.relief(j, sb)["state"])
        if got != (e["old"], e["new"]):
            mismatches.append((k, "expected %s->%s, tool %s->%s" % (e["old"], e["new"], *got)))
        if got[0] != got[1] and k not in reported_relief:
            mismatches.append((k, "changed but not reported"))
    for t in sorted(set(a.tag) & set(b.tag)):
        if a.n[a.tag[t]]["role"] != "equipment": continue
        va, vb = (set(n.isolation(n.tag[t])[0]) for n in (a, b))
        diff = (len(vb - va), len(va - vb))
        want = (c["isolation_added"].get(t, 0), c["isolation_removed"].get(t, 0))
        if diff != want:
            mismatches.append((t, "isolation valves: expected +%d -%d, tool +%d -%d" % (*want, *diff)))
        if any(diff) and t not in reported_iso:
            mismatches.append((t, "isolation changed but not reported"))
    return mismatches, len(c["expect"]), len(r["relief"]), [k for k in reported_relief if k not in expected_keys]


if __name__ == "__main__":
    cases = json.loads(pathlib.Path(sys.argv[1]).read_text())
    matched = total_states = 0
    for c in cases:
        mismatches, n, _, extra = score_case(c)
        total_states += n
        matched += not mismatches
        if mismatches or extra:
            lines = ["\n   %s: %s" % x for x in mismatches] + (["\n   extra report: %s" % extra] if extra else [])
            print(c["id"], c["title"], *lines)
    print("%d/%d cases match, %d state checks" % (matched, len(cases), total_states))
    sys.exit(matched != len(cases))
