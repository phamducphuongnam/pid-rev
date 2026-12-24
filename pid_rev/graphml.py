# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Reader for the PID2Graph GraphML files (Zenodo 14803338, CC BY-SA 4.0; the data is not shipped here).

What the labels do NOT say, and what this reader does about it:
- no tags: `names=True` uses the file's own node ids as stand-in tags. They only match between two files made from the same source.
- no flow direction: every edge has dir=False, ok=False. A check valve then blocks nothing and the inlet of a relief valve cannot be told
  from its outlet, so a relief path can look better than it is. Every result is marked unconfirmed.
- one class "valve": manual, control, check and relief valves look the same. All are read as shut-off valves of unknown type (kind "valve").
  No relief device is ever reported from this data, so "none" says nothing about the plant.
- one class "general" for every other symbol: read as an item that pressure is not followed through.
"""
import xml.etree.ElementTree as ET

NS = "{http://graphml.graphdrawing.org/xmlns}"
ROLE = {"valve": "manual", "tank": "equipment", "pump": "equipment", "general": "equipment", "inlet/outlet": "boundary"}
WARN = ("valve type is not in the data: every valve is read as a shut-off valve, relief and check valves cannot be recognised",
        "flow direction is not in the data: no result here is confirmed", "no tags in the data: node ids are used as names")


def read_graphml(path, names=True):
    root = ET.parse(path).getroot(); key = {k.get("id"): k.get("attr.name") for k in root.iter(NS + "key")}; g = root.find(NS + "graph")
    val = lambda x, name: next((d.text for d in x.iter(NS + "data") if key[d.get("key")] == name), None)
    nodes = {}
    for x in g.iter(NS + "node"):
        i, k = x.get("id"), val(x, "label")
        if k == "background": continue
        r = ROLE.get(k, "pass")
        nodes[i] = {"id": i, "tag": i if names and r in ("equipment", "boundary") else None, "kind": k, "role": r, "closed": False, "ok": k not in ("valve", "general")}
    edges = [{"a": e.get("source"), "b": e.get("target"), "service": None, "ok": False, "dir": False} for e in g.iter(NS + "edge") if e.get("source") in nodes and e.get("target") in nodes]
    return {"nodes": nodes, "edges": edges, "warnings": list(WARN)}
