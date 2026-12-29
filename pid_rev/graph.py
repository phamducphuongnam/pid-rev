# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Neutral P&ID graph and the reader for pid-to-kg `graph.json`.

Node: id, tag (None if not printed), kind, role, closed (drawn normally closed), ok (reading confirmed).
Edge: a, b (drawn flow a -> b), service (None if unknown), ok (existence and direction confirmed),
      dir (False: flow direction not drawn), line (line number, if printed).
Graph: nodes ({id: node}), edges, and optionally warnings (list of text), sheets (set of sheet names), drawings (text of the
       title blocks) and off_pipe (tags of instruments the reader placed beside the pipe rather than in it).
Roles: equipment, boundary, relief, manual, powered, check, pass (anything that lets pressure through). A node may also carry
       locked: True, for a valve drawn locked or car-sealed in its position, and
       stated: False, for a valve whose normal position is not written on the drawing (it is then read as open).

    g = {"nodes": {}, "edges": []}
    for i, kind, role in (("V-1", "vessel", "equipment"), ("HV-1", "gate_valve", "manual"), ("PSV-1", "relief_valve", "relief")):
        g["nodes"][i] = {"id": i, "tag": i, "kind": kind, "role": role, "closed": False, "ok": True}
    for a, b in (("V-1", "HV-1"), ("HV-1", "PSV-1")):
        g["edges"].append({"a": a, "b": b, "service": None, "ok": True, "dir": True, "line": None})
"""
import collections
import json
import pathlib
import re
from xml.etree import ElementTree

BLIND = {"blind", "spade", "blind_flange", "line_blind", "flange_blind", "spectacle_blind"}
MANUAL = BLIND | {"manual_valve", "gate_valve", "globe_valve", "ball_valve", "butterfly_valve", "plug_valve", "knife_gate_valve",
          "diaphragm_valve", "pinch_valve", "needle_valve"}
POWERED = {"control_valve", "on_off_valve", "solenoid_valve", "motor_operated_valve", "pressure_regulator", "three_way_valve"}
RELIEF = {"relief_valve", "rupture_disc", "safety_valve", "safety_relief_valve", "pressure_relief_valve", "pressure_safety_valve", "bursting_disc",
          "thermal_relief_valve", "thermal_safety_valve", "breather_valve", "pressure_vacuum_valve"}
CHECK = {"check_valve", "swing_check_valve", "lift_check_valve", "non_return_valve", "stop_check_valve"}
OTHER_VALVE = {"vacuum_breaker"}  # named like a valve or not, but neither shuts the line nor protects against overpressure
VESSEL = {"tank", "vessel", "pressure_vessel", "column", "reactor", "agitated_tank", "separator", "scrubber", "header",
          "drum", "knockout_drum", "flash_drum", "surge_drum", "steam_drum", "receiver", "accumulator", "tower", "storage_tank"}
COLLECTOR = {"header", "flare_header", "knockout_drum", "flare_drum", "blowdown_drum", "seal_drum"}     # a relief stream only passes through these
VESSEL |= COLLECTOR
POSITIVE = {"positive_displacement_pump", "metering_pump", "positive_displacement_compressor"}        # can overpressure its own discharge line
MACHINE = {"pump", "centrifugal_pump", "positive_displacement_pump", "metering_pump", "slurry_pump", "sump_pump",
           "compressor", "positive_displacement_compressor", "blower", "fan"}
SURE = 0.8            # reading confidence from which an item or a line counts as confirmed
SURE_OFF_PAGE = 0.7   # the same for a line joined across two sheets
CLOSED = {"closed", "nc", "normally_closed", "normal_closed", "locked_closed", "lc", "car_sealed_closed", "csc"}
OPEN = {"", "open", "no", "normally_open", "normal_open", "locked_open", "lo", "car_sealed_open", "cso"}
LOCKED = {"locked_closed", "lc", "car_sealed_closed", "csc", "locked_open", "lo", "car_sealed_open", "cso"}


def role(kind):
    if kind in MANUAL: return "manual"
    if kind in RELIEF: return "relief"
    if kind in CHECK: return "check"
    if kind in POWERED: return "powered"
    if kind and kind.endswith("valve") and kind not in OTHER_VALVE: return "powered"  # unknown type: it may shut, and it is no isolation point
    return "pass"


def _word(x):
    return str(x or "").strip().lower().replace(" ", "_").replace("-", "_")


def _snake(x):
    return re.sub(r"(?<=[a-z])(?=[A-Z])", "_", x).lower()


def _title_block(a):
    return ", ".join(x for x in (a.get("drawing_number"), a.get("revision") and "revision %s" % a["revision"], a.get("issue_status")) if x)


def _confidence(x):
    return 1 if x.get("confidence") is None else x["confidence"]


def fill_service(nodes, edges):
    """Give a pipe run the one service printed on it. The run ends at equipment, boundaries and relief devices."""
    parent = {}

    def find(x):
        while parent.setdefault(x, x) != x:
            parent[x] = parent[parent[x]]
            x = parent[x]
        return x

    for k, e in enumerate(edges):
        for end in (e["a"], e["b"]):
            if nodes[end]["role"] not in ("equipment", "boundary", "relief"): parent[find(("edge", k))] = find(end)
    printed = collections.defaultdict(set)
    for k, e in enumerate(edges):
        if e["service"]: printed[find(("edge", k))].add(e["service"])
    for k, e in enumerate(edges):
        names = printed[find(("edge", k))]
        if not e["service"] and len(names) == 1: e["service"] = next(iter(names))


def read_pidkg(g):
    nodes, edges, warnings = {}, [], []
    keep = {"Equipment", "PipeSegment", "Component", "Instrument", "OffPageConnector", "Boundary"}
    service = {n["id"]: ((n.get("attributes") or {}).get("service") or "").strip() or None for n in g["nodes"]}
    flow = [e for e in g["edges"] if e["type"] == "FLOWS_TO"]
    used = {x for e in flow for x in (e["source"], e["target"])}
    for i in g.get("issues") or []:
        if _word(i.get("severity")) not in ("", "info"): warnings.append(i.get("message") or i.get("code") or "issue without a message")
    for n in g["nodes"]:
        if n["type"] not in keep or (n["id"] not in used and n["type"] != "Equipment"): continue
        a, kind = n.get("attributes") or {}, n.get("kind")
        what = {"Equipment": "equipment", "Boundary": "boundary"}.get(n["type"]) or (role(kind) if n["type"] == "Component" else "pass")
        position, known = _word(a.get("normal_position")), True
        if position not in CLOSED | OPEN:
            known = False
            warnings.append("%s: normal position '%s' is not understood, read as open and not confirmed" % (n.get("tag") or n["id"], a["normal_position"]))
        shut = position in CLOSED or (not position and kind in BLIND and kind != "spectacle_blind")
        if kind == "spectacle_blind" and not position:
            known = False
            warnings.append("%s: the drawing does not say whether this spectacle blind is open or closed, read as open and not confirmed" % (n.get("tag") or n["id"]))
        if what == "powered" and kind not in POWERED:
            known = False
            warnings.append("%s: valve type '%s' is not known, read as a valve that can shut but is no isolation point, not confirmed" % (n.get("tag") or n["id"], kind))
        nodes[n["id"]] = {"id": n["id"], "tag": n.get("tag") or (n["id"] if what == "boundary" else None), "kind": kind or _snake(n["type"]), "role": what,
                          "closed": shut, "locked": position in LOCKED, "stated": bool(position), "ok": known and _confidence(n) >= SURE}
    for e in flow:
        if e["source"] not in nodes or e["target"] not in nodes: continue
        a = e.get("attributes") or {}
        drawn = _word(a.get("flow_direction")) or "shown"
        edges.append({"a": e["source"], "b": e["target"], "service": service.get(e["source"]) or service.get(e["target"]), "line": a.get("line_number"),
                      "dir": drawn in ("shown", "inferred"),
                      "ok": drawn == "shown" and _confidence(e) >= (SURE_OFF_PAGE if a.get("off_page") else SURE)})
    fill_service(nodes, edges)
    return {"nodes": nodes, "edges": edges, "warnings": warnings, "sheets": {n["id"] for n in g["nodes"] if n["type"] == "Sheet"},
            "drawings": sorted({_title_block(n.get("attributes") or {}) for n in g["nodes"] if n["type"] == "Sheet"} - {""}),
            "off_pipe": {n["tag"] for n in g["nodes"] if n["type"] == "Instrument" and n.get("tag") and n["id"] not in used}}


def load(path):
    """Read a pid-to-kg graph.json or a DEXPI / Proteus XML file."""
    path = pathlib.Path(path)
    if path.suffix.lower() in (".pdf", ".dwg", ".dxf", ".png", ".jpg", ".jpeg", ".tif", ".tiff"):
        raise ValueError("%s: PDF, image, DWG and DXF files are not read. Export the drawing as DEXPI XML or Proteus XML, or pass a graph.json" % path)
    if path.suffix.lower() == ".xml":
        from .dexpi import read_dexpi
        try:
            return read_dexpi(path)
        except ElementTree.ParseError as e:
            raise ValueError("%s: not a readable XML file (%s)" % (path, e)) from e
    g = json.loads(path.read_text(encoding="utf-8"))
    if not (isinstance(g, dict) and isinstance(g.get("nodes"), list) and isinstance(g.get("edges"), list)):
        raise ValueError("%s: not a pid-to-kg graph.json" % path)
    try:
        return read_pidkg(g)
    except (KeyError, TypeError, AttributeError) as e:
        raise ValueError("%s: not a pid-to-kg graph.json (%s: %s)" % (path, type(e).__name__, e)) from e
