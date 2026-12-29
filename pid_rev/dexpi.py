# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""DEXPI reader: DEXPI 2.0.1 native XML and legacy Proteus XML -> neutral pid_rev graph."""
import collections
import pathlib
import re
import xml.etree.ElementTree as ET

from .graph import fill_service

# Map DEXPI 2.0.1 / Proteus local class names to (kind, role, closed).
CLASS_MAP = {
    # Manual valves
    "GateValve": ("gate_valve", "manual", False),
    "GlobeValve": ("globe_valve", "manual", False),
    "AngleGlobeValve": ("globe_valve", "manual", False),
    "BallValve": ("ball_valve", "manual", False),
    "AngleBallValve": ("ball_valve", "manual", False),
    "ButterflyValve": ("butterfly_valve", "manual", False),
    "PlugValve": ("plug_valve", "manual", False),
    "AnglePlugValve": ("plug_valve", "manual", False),
    "NeedleValve": ("needle_valve", "manual", False),
    "DiaphragmValve": ("diaphragm_valve", "manual", False),
    "PinchValve": ("pinch_valve", "manual", False),
    "KnifeGateValve": ("knife_gate_valve", "manual", False),
    "AngleValve": ("manual_valve", "manual", False),
    "StraightwayValve": ("manual_valve", "manual", False),
    "ManualValve": ("manual_valve", "manual", False),
    "HandValve": ("manual_valve", "manual", False),
    "ShutOffValve": ("manual_valve", "manual", False),
    "TightShutOffValve": ("manual_valve", "manual", False),
    # Blinds / spades (closed by construction); spacer is open
    "BlindFlange": ("blind", "manual", True),
    "LineBlind": ("blind", "manual", True),
    "FlangeBlind": ("blind", "manual", True),
    "PipeFlangeSpade": ("blind", "manual", True),
    "Spade": ("blind", "manual", True),
    "SpectacleBlind": ("spectacle_blind", "manual", False),       # open or closed only if the file says so
    "PipeFlangeSpacer": ("pipe_spacer", "pass", False),
    "Spacer": ("pipe_spacer", "pass", False),
    # Powered / operated valves (bare OperatedValve refined by port count & actuators)
    "OperatedValve": ("on_off_valve", "powered", False),
    "ControlValve": ("control_valve", "powered", False),
    "OnOffValve": ("on_off_valve", "powered", False),
    "SolenoidValve": ("solenoid_valve", "powered", False),
    "MotorOperatedValve": ("motor_operated_valve", "powered", False),
    "PressureRegulator": ("pressure_regulator", "powered", False),
    "PressureReducerCornerValve": ("pressure_regulator", "powered", False),
    "ThreeWayValve": ("three_way_valve", "powered", False),
    "ActuatedValve": ("control_valve", "powered", False),
    "SafetyShutoffValve": ("on_off_valve", "powered", False),
    # Check valves
    "CheckValve": ("check_valve", "check", False),
    "SwingCheckValve": ("check_valve", "check", False),
    "GlobeCheckValve": ("check_valve", "check", False),
    # Relief devices (FlameArrestor is NOT pressure relief)
    "SafetyValveOrFitting": ("relief_valve", "relief", False),
    "SpringLoadedGlobeSafetyValve": ("relief_valve", "relief", False),
    "SpringLoadedAngleGlobeSafetyValve": ("relief_valve", "relief", False),
    "BreatherValve": ("relief_valve", "relief", False),
    "SafetyValve": ("relief_valve", "relief", False),
    "AngleSafetyValve": ("relief_valve", "relief", False),
    "ReliefValve": ("relief_valve", "relief", False),
    "PressureReliefValve": ("relief_valve", "relief", False),
    "PressureSafetyValve": ("relief_valve", "relief", False),
    "SafetyReliefValve": ("relief_valve", "relief", False),
    "SpringLoadedSafetyValve": ("relief_valve", "relief", False),
    "RuptureDisc": ("rupture_disc", "relief", False),
    "RuptureDisk": ("rupture_disc", "relief", False),
    "BurstingDisc": ("rupture_disc", "relief", False),
    # Pass-through piping fittings and inline measuring elements
    "FlameArrestor": ("flame_arrestor", "pass", False),
    "PipeTee": ("tee", "pass", False),
    "Tee": ("tee", "pass", False),
    "PipeReducer": ("reducer", "pass", False),
    "Reducer": ("reducer", "pass", False),
    "ConcentricDiameterChange": ("reducer", "pass", False),
    "PipeFitting": ("fitting", "pass", False),
    "PipingNetworkBranch": ("tee", "pass", False),
    "PipeBreak": ("pipe_break", "pass", False),
    "PipeCoupling": ("coupling", "pass", False),
    "ClampedFlangeCoupling": ("coupling", "pass", False),
    "Flange": ("flange", "pass", False),
    "FlangedConnection": ("flange", "pass", False),
    "Compensator": ("compensator", "pass", False),
    "Hose": ("hose", "pass", False),
    "Penetration": ("penetration", "pass", False),
    "Strainer": ("strainer", "pass", False),
    "ConicalStrainer": ("strainer", "pass", False),
    "SightGlass": ("sight_glass", "pass", False),
    "IlluminatedSightGlass": ("sight_glass", "pass", False),
    "InLineMixer": ("inline_mixer", "pass", False),
    "RestrictionOrifice": ("restriction_orifice", "pass", False),
    "Sensorwell": ("sensorwell", "pass", False),
    "Silencer": ("silencer", "pass", False),
    "SteamTrap": ("steam_trap", "pass", False),
    "VentLine": ("vent_line", "pass", False),
    "PropertyBreak": ("property_break", "pass", False),
    "InlineMeasuringElement": ("inline_instrument", "pass", False),
    "ElectromagneticFlowMeter": ("flow_element", "pass", False),
    "FlowMeasuringElement": ("flow_element", "pass", False),
    "FlowNozzle": ("flow_element", "pass", False),
    "InlinePrimaryElement": ("flow_element", "pass", False),
    "FlowLimiterWithPressureRecuperation": ("flow_element", "pass", False),
    "MassFlowMeasuringElement": ("flow_element", "pass", False),
    "PositiveDisplacementFlowMeter": ("flow_element", "pass", False),
    "TurbineFlowMeter": ("flow_element", "pass", False),
    "VariableAreaFlowMeter": ("flow_element", "pass", False),
    "VenturiTube": ("flow_element", "pass", False),
    "VolumeFlowMeasuringElement": ("flow_element", "pass", False),
    # Equipment - vessels (pressure passes through in compare.py)
    "Tank": ("tank", "equipment", False),
    "Silo": ("tank", "equipment", False),
    "Vessel": ("vessel", "equipment", False),
    "Drum": ("vessel", "equipment", False),
    "PressureVessel": ("pressure_vessel", "equipment", False),
    "VesselWithDishedHeadsWithOptionalAgitator": ("vessel", "equipment", False),
    "Vessel/Column": ("vessel", "equipment", False),
    "VerticalDrums": ("vessel", "equipment", False),
    "BubbleTrayColumn": ("column", "equipment", False),
    "ProcessColumn": ("column", "equipment", False),
    "Column": ("column", "equipment", False),
    "ColumnSection": ("column", "equipment", False),
    "TaggedColumnSection": ("column", "equipment", False),
    "SubTaggedColumnSection": ("column", "equipment", False),
    "Reactor": ("reactor", "equipment", False),
    "AgitatedTank": ("agitated_tank", "equipment", False),
    "Separator": ("separator", "equipment", False),
    "ElectricalSeparator": ("separator", "equipment", False),
    "GravitationalSeparator": ("separator", "equipment", False),
    "MechanicalSeparator": ("separator", "equipment", False),
    "ScrubbingSeparator": ("scrubber", "equipment", False),
    "Scrubber": ("scrubber", "equipment", False),
    "Header": ("header", "equipment", False),
    "FlareHeader": ("flare_header", "equipment", False),
    "KnockoutDrum": ("knockout_drum", "equipment", False),
    # Equipment - machines (suction / discharge split in compare.py)
    "Pump": ("pump", "equipment", False),
    "EjectorPump": ("pump", "equipment", False),
    "CentrifugalPump": ("centrifugal_pump", "equipment", False),
    "ReciprocatingPump": ("positive_displacement_pump", "equipment", False),
    "RotaryPump": ("positive_displacement_pump", "equipment", False),
    "DisplacementPump": ("positive_displacement_pump", "equipment", False),
    "PositiveDisplacementPump": ("positive_displacement_pump", "equipment", False),
    "Pumps": ("pump", "equipment", False),
    "Compressor": ("compressor", "equipment", False),
    "AxialCompressor": ("compressor", "equipment", False),
    "CentrifugalCompressor": ("compressor", "equipment", False),
    "ReciprocatingCompressor": ("positive_displacement_compressor", "equipment", False),
    "RotaryCompressor": ("positive_displacement_compressor", "equipment", False),
    "AirEjector": ("compressor", "equipment", False),
    "Blower": ("blower", "equipment", False),
    "AxialBlower": ("blower", "equipment", False),
    "CentrifugalBlower": ("blower", "equipment", False),
    "Fan": ("fan", "equipment", False),
    "AxialFan": ("fan", "equipment", False),
    "RadialFan": ("fan", "equipment", False),
    # Equipment - heat exchangers & other process equipment
    "HeatExchanger": ("heat_exchanger", "equipment", False),
    "HeatExchangers": ("heat_exchanger", "equipment", False),
    "PlateAndShellHeatExchanger": ("heat_exchanger", "equipment", False),
    "ShellAndTubeHeatExchanger": ("heat_exchanger", "equipment", False),
    "Shell&TubeExchangers": ("heat_exchanger", "equipment", False),
    "PlateHeatExchanger": ("heat_exchanger", "equipment", False),
    "TubularHeatExchanger": ("heat_exchanger", "equipment", False),
    "SpiralHeatExchanger": ("heat_exchanger", "equipment", False),
    "AirCoolingSystem": ("heat_exchanger", "equipment", False),
    "ThinFilmEvaporator": ("heat_exchanger", "equipment", False),
    "Boiler": ("heater", "equipment", False),
    "ElectricHeater": ("heater", "equipment", False),
    "Furnace": ("heater", "equipment", False),
    "Heater": ("heater", "equipment", False),
    "SteamGenerator": ("heater", "equipment", False),
    "CoolingTower": ("cooling_tower", "equipment", False),
    "DryCoolingTower": ("cooling_tower", "equipment", False),
    "SprayCooler": ("cooling_tower", "equipment", False),
    "WetCoolingTower": ("cooling_tower", "equipment", False),
    "Filter": ("filter", "equipment", False),
    "GasFilter": ("filter", "equipment", False),
    "LiquidFilter": ("filter", "equipment", False),
    "Mixer": ("mixer", "equipment", False),
    "Kneader": ("mixer", "equipment", False),
    "RotaryMixer": ("mixer", "equipment", False),
    "StaticMixer": ("mixer", "equipment", False),
    "Agitator": ("mixer", "equipment", False),
    "Centrifuge": ("centrifuge", "equipment", False),
    "FilteringCentrifuge": ("centrifuge", "equipment", False),
    "SedimentalCentrifuge": ("centrifuge", "equipment", False),
    "Dryer": ("dryer", "equipment", False),
    "ConvectionDryer": ("dryer", "equipment", False),
    "HeatedSurfaceDryer": ("dryer", "equipment", False),
    "Sieve": ("sieve", "equipment", False),
    "RevolvingSieve": ("sieve", "equipment", False),
    "StationarySieve": ("sieve", "equipment", False),
    "VibratingSieve": ("sieve", "equipment", False),
    "Turbine": ("turbine", "equipment", False),
    "GasTurbine": ("turbine", "equipment", False),
    "SteamTurbine": ("turbine", "equipment", False),
    "Flare": ("flare", "equipment", False),
    "Chimney": ("chimney", "equipment", False),
    "WasteGasEmitter": ("waste_gas_emitter", "equipment", False),
    "Motor": ("motor", "equipment", False),
    "AlternatingCurrentMotor": ("motor", "equipment", False),
    "DirectCurrentMotor": ("motor", "equipment", False),
    "CombustionEngine": ("engine", "equipment", False),
    "ElectricGenerator": ("generator", "equipment", False),
    "AlternatingCurrentGenerator": ("generator", "equipment", False),
    "DirectCurrentGenerator": ("generator", "equipment", False),
    "Burner": ("burner", "equipment", False),
    "Crusher": ("crusher", "equipment", False),
    "Grinder": ("grinder", "equipment", False),
    "Mill": ("mill", "equipment", False),
    "Extruder": ("extruder", "equipment", False),
    "RotatingExtruder": ("extruder", "equipment", False),
    "ReciprocatingExtruder": ("extruder", "equipment", False),
    "Agglomerator": ("agglomerator", "equipment", False),
    "RotatingGrowthAgglomerator": ("agglomerator", "equipment", False),
    "RotatingPressureAgglomerator": ("agglomerator", "equipment", False),
    "ReciprocatingPressureAgglomerator": ("agglomerator", "equipment", False),
    "Feeder": ("feeder", "equipment", False),
    "Conveyor": ("conveyor", "equipment", False),
    "Lift": ("lift", "equipment", False),
    "LoadingUnloadingSystem": ("loading_system", "equipment", False),
    "StationaryTransportSystem": ("transport_system", "equipment", False),
    "Weigher": ("weigher", "equipment", False),
    "BatchWeigher": ("weigher", "equipment", False),
    "ContinuousWeigher": ("weigher", "equipment", False),
    "PackagingSystem": ("packaging_system", "equipment", False),
    "EquipmentVent": ("equipment_vent", "equipment", False),
    "MobileTransportSystem": ("mobile_container", "equipment", False),
    "TransportableContainer": ("mobile_container", "equipment", False),
    "Truck": ("mobile_container", "equipment", False),
    "RailWaggon": ("mobile_container", "equipment", False),
    "Ship": ("mobile_container", "equipment", False),
    "ForkliftTruck": ("mobile_container", "equipment", False),
}

NOZZLE_CLASSES = {"Nozzle", "ProcessNozzle", "InstrumentNozzle", "AccessNozzle"}
OPC_CLASSES = {"PipeOffPageConnector", "FlowInPipeOffPageConnector", "FlowOutPipeOffPageConnector"}
CONN_CLASSES = {"Pipe", "DirectPipingConnection"}
POSITION_PROPS = {
    "normalposition", "normalstate", "normalvalveposition", "defaultposition",
    "valveposition", "operatingposition", "normalstaterepresentation", "opencloseposition", "handvalveposition",
}
BOOL_CLOSED_PROPS = {"normallyclosed", "isnormallyclosed", "isclosed", "closed", "lockedclosed", "islockedclosed", "carsealedclosed", "iscarsealedclosed"}
BOOL_OPEN_PROPS = {x.replace("closed", "open") for x in BOOL_CLOSED_PROPS}
CLOSED_VALS = {
    "closed", "close", "nc", "normallyclosed", "lc", "lockedclosed",
    "csc", "carsealedclosed", "shut",
}
OPEN_VALS = {
    "open", "opened", "no", "normallyopen", "lo", "lockedopen",
    "cso", "carsealedopen",
}
TRUE_VALS = {"true", "1", "yes", "y"}
FALSE_VALS = {"false", "0", "no", "n"}
RELIEF_TAG_CLASSES = {c for c, (_, r, _) in CLASS_MAP.items() if r == "relief"}      # their tag may be in PositionNumber
GROUPS = {"PlantSection", "PlantSystem", "PlantTrain", "PlantArea", "ProcessPlant", "IndustrialComplex"}     # hold equipment, are none themselves
PROTEUS_WARN = (
    "Proteus XML: every CAD system writes this file in its own way. Check the valve and line count against the drawing"
)


def _local(tag):
    return tag.rsplit("}", 1)[-1] if "}" in tag else tag


def _norm(s):
    return "".join(ch for ch in s.lower() if ch.isalnum())


def _cls(type_attr):
    return (type_attr or "").rsplit(".", 1)[-1].rsplit("/", 1)[-1]


def _ref_ids(val):
    return [tok[1:] if tok.startswith("#") else tok for tok in (val or "").split() if tok]


def _data(obj):
    out = {}
    for ch in obj:
        if ch.tag != "Data":
            continue
        prop = ch.get("property")
        if not prop:
            continue
        for sub in ch:
            if sub.tag == "String":
                out[prop] = (sub.text or "").strip()
            elif sub.tag == "Boolean":
                out[prop] = (sub.text or "").strip().lower()
            elif sub.tag in ("Integer", "Double"):
                out[prop] = (sub.text or "").strip()
            elif sub.tag == "DataReference":
                out[prop] = (sub.get("data") or "").strip()
            elif sub.tag == "AggregatedDataValue":
                sv = sub.find(".//Data[@property='Value']/String")
                if sv is not None and sv.text:
                    out[prop] = sv.text.strip()
    return out


def _refs(obj):
    out = {}
    for ch in obj:
        if ch.tag == "References" and ch.get("property"):
            out[ch.get("property")] = _ref_ids(ch.get("objects"))
    return out


def _children(obj, prop):
    for ch in obj:
        if ch.tag == "Components" and ch.get("property") == prop:
            yield from (c for c in ch if c.tag == "Object")


def _word(val):
    """'Plant/Enum.NormallyClosedPosition' -> 'normallyclosed'"""
    w = _norm(_cls(val))
    for end in ("position", "valve", "state"): w = w.removesuffix(end) or w
    return w


def _held(x):
    """Does this property or value speak of a valve locked or car-sealed in its position?"""
    return _word(x) in ("lo", "lc", "cso", "csc") or _word(x).removeprefix("is").startswith(("locked", "carsealed"))


def _position_closed(attrs, unknown_pos):
    """(closed, understood, stated). Two properties that contradict each other are not understood."""
    # FailAction (FailClose/FailOpen) is NOT a drawn normal position and must not set closed.
    found, clear = set(), True
    for prop, val in attrs.items():
        name, v = _norm(prop), _word(val) if val else ""
        yes_no = name in BOOL_CLOSED_PROPS | BOOL_OPEN_PROPS
        if not v or not (yes_no or name in POSITION_PROPS): continue
        if yes_no and v in FALSE_VALS and _held(prop): continue                 # not locked open says nothing about closed
        if yes_no and v in TRUE_VALS | FALSE_VALS: found.add((v in TRUE_VALS) == (name in BOOL_CLOSED_PROPS))
        elif v in CLOSED_VALS | OPEN_VALS: found.add(v in CLOSED_VALS)
        else:
            unknown_pos.append((prop, _cls(val)))
            clear = False
    if len(found) > 1: unknown_pos.append(("position", "stated both open and closed"))
    return True in found, clear and len(found) < 2, bool(found)


def _locked(attrs):
    """Drawn locked or car-sealed in its position?"""
    return any(v and ((_norm(p) in POSITION_PROPS and _held(v)) or (_norm(p) in BOOL_CLOSED_PROPS | BOOL_OPEN_PROPS and _held(p) and _word(v) in TRUE_VALS)) for p, v in attrs.items())


def _unknown_warning(counts):
    return [
        f"unknown DEXPI class '{cls}' ({n}): treated as non-passing (unconfirmed)"
        for cls, n in sorted(counts.items())
    ]


def _pair_opcs(opcs, warnings):
    """Return list of (a_id, b_id, directional) pairs among off-page connectors in this file."""
    paired, by_num = set(), collections.defaultdict(list)
    for oid, info in opcs.items():
        if info["num"]:
            by_num[(info["num"], info["dwg"])].append(oid)
            if info["dwg"]:
                by_num[(info["num"], "")].append(oid)
    pairs = []

    def link(u, v):
        if u == v or u in paired or v in paired or u not in opcs or v not in opcs:
            return
        fu, fv = opcs[u]["flow"], opcs[v]["flow"]
        if fu == "out" and fv == "in":
            pairs.append((u, v, True))
        elif fu == "in" and fv == "out":
            pairs.append((v, u, True))
        else:
            pairs.append((u, v, False))
        paired.add(u)
        paired.add(v)
        su, sv = opcs[u]["service"], opcs[v]["service"]
        if su and sv and su != sv:
            warnings.append(f"joined off-page connectors {u} ({su}) and {v} ({sv}) have different fluid codes")

    for oid, info in opcs.items():
        if oid in paired:
            continue
        target = info.get("ref_obj")
        if target:
            link(oid, target)
    for oid, info in opcs.items():
        if oid in paired or not info.get("ref_num"):
            continue
        cands = [x for x in by_num.get((info["ref_num"], info.get("ref_dwg", "")), []) if x != oid and x not in paired]
        if len(cands) == 1:
            link(oid, cands[0])
        elif len(cands) > 1:
            warnings.append(f"ambiguous off-page connector reference '{info['ref_num']}' ({len(cands)} candidates): left as boundary")
    # Fallback: exactly two OPCs sharing the same explicit PipeConnectorNumber, with no contradicting ConnectorReference
    # and not both drawn with the same flow direction
    plain = collections.defaultdict(list)
    for oid, info in opcs.items():
        if info["num"]: plain[info["num"]].append(oid)
    for num, ids in sorted(plain.items()):
        settled = [x for x in ids if x in paired or opcs[x].get("ref_obj") or opcs[x].get("ref_num")]
        if len(settled) == len(ids) or len(ids) == 2 and settled: continue
        if len(ids) == 2:
            flows = {opcs[x]["flow"] for x in ids}
            if len(flows) == 1 and None not in flows: warnings.append(f"off-page connectors '{num}' both carry the flow {flows.pop()}: left as boundary")
            else: link(ids[0], ids[1])
        elif len(ids) > 2:
            warnings.append(f"off-page connector number '{num}' appears {len(ids)} times: left as boundary")
    return pairs, paired


def _resolve_component(cls, data, node_count, actuated, unknown_counts, bare_operated):
    """Map a piping component class to (kind, role, closed, ok, position stated)."""
    if cls not in CLASS_MAP:
        unknown_counts[cls] += 1
        return f"unknown:{cls}", "boundary", False, False, False
    kind, role, base_closed = CLASS_MAP[cls]
    if cls == "OperatedValve":
        nports = _cls(data.get("NumberOfPorts", ""))
        if node_count == 3 or nports == "ThreePortValve":
            kind = "three_way_valve"
        elif nports == "FourPortValve":
            kind = "on_off_valve"
        elif not actuated:
            bare_operated.append(cls)
        role = "powered"
    elif actuated and role == "manual" and not base_closed:
        kind, role = "control_valve", "powered"
    pos_closed, pos_ok, stated = _position_closed(data, unknown_pos := [])
    if kind == "spectacle_blind" and not stated:
        bare_operated.append("blind")
        pos_ok = False
    if unknown_pos:
        bare_operated.extend(f"pos:{p}={v}" for p, v in unknown_pos)
    return kind, role, pos_closed if stated else base_closed, pos_ok, stated


def _one_way(val):
    """Does the drawn flow run from source to target? Anything but a plain statement of it (dual, unknown, reverse) does not count."""
    w = _norm(_cls(val))
    return not w or w.startswith(("single", "forward", "oneway", "unidirectional", "sourcetotarget"))


def _build_edges_and_opcs(raw_conns, opcs, nodes, nozzle_owner, svc_fallback, warnings):
    opc_pairs, paired_opcs = _pair_opcs(opcs, warnings)
    for oid, info in opcs.items():
        is_paired = oid in paired_opcs
        tag = info["num"] if info["num"] and not is_paired else None
        nodes[oid] = {
            "id": oid, "tag": tag, "kind": "off_page_connector",
            "role": "pass" if is_paired else "boundary",
            "closed": False, "ok": is_paired,
        }

    edges, open_ends, missing_refs = [], 0, 0

    def map_end(ref_id, cid, side):
        nonlocal open_ends, missing_refs
        if not ref_id:
            open_ends += 1
            nid = f"_open_{cid}_{side}"
            nodes[nid] = {"id": nid, "tag": None, "kind": "open_end", "role": "pass", "closed": False, "ok": False}
            return nid, False
        if ref_id in nozzle_owner:
            return nozzle_owner[ref_id], True
        if ref_id in nodes:
            return ref_id, True
        missing_refs += 1
        nid = f"_missing_{ref_id}"
        if nid not in nodes:
            nodes[nid] = {"id": nid, "tag": None, "kind": "missing_ref", "role": "boundary", "closed": False, "ok": False}
        return nid, False

    for cid, src, tgt, svc, line, dual in raw_conns:
        if not src and not tgt:
            open_ends += 1
            continue
        a, va = map_end(src, cid, "src")
        b, vb = map_end(tgt, cid, "tgt")
        if svc is None:
            svc = svc_fallback.get(a) or svc_fallback.get(b)
        edges.append({"a": a, "b": b, "service": svc, "line": line, "ok": not dual and va and vb, "dir": not dual})

    opc_svc, opc_line = {}, {}
    for e in edges:
        for end in (e["a"], e["b"]):
            if end in opcs:
                if e["service"] and end not in opc_svc:
                    opc_svc[end] = e["service"]
                if e["line"] and end not in opc_line:
                    opc_line[end] = e["line"]
    for u, v, directional in opc_pairs:
        edges.append({
            "a": u, "b": v,
            "service": opc_svc.get(u) or opc_svc.get(v) or opcs[u]["service"] or opcs[v]["service"],
            "line": opc_line.get(u) or opc_line.get(v),
            "ok": directional, "dir": directional,
        })

    if open_ends:
        warnings.append(f"{open_ends} pipe connection(s) have an open/missing endpoint: marked unconfirmed")
    if missing_refs:
        warnings.append(f"{missing_refs} pipe endpoint reference(s) did not resolve in file: treated as non-passing")
    return edges


def _prune_unused(nodes, edges, warnings):
    used = {x for e in edges for x in (e["a"], e["b"])}
    drop, disconnected = [], 0
    for nid, n in nodes.items():
        if nid in used or n["role"] == "equipment":
            continue
        if n["role"] in ("manual", "powered", "check", "relief") or n["kind"].startswith("unknown:"):
            disconnected += 1
        else:
            drop.append(nid)
    for nid in drop:
        del nodes[nid]
    if disconnected:
        warnings.append(f"{disconnected} valve/relief/unknown item(s) have no pipe connections")


def _read_dexpi2(root):
    warnings = []
    plant = next((o for o in root.iter("Object") if _cls(o.get("type")) == "PlantModel"), None)
    if plant is None:
        raise ValueError("DEXPI 2.0.1 file has no PlantModel object")

    nozzle_owner = {}
    orphan_nozzles = []
    equipment = {}
    actuated_by = {}
    pif_tags = set()
    inline_tags = set()
    items = {}
    opcs = {}
    conns = []
    unknown_counts = collections.Counter()
    bare_operated = []

    def own_nodes(obj, owner):
        """A pipe may name the piping node of an item instead of the item."""
        for n in _children(obj, "Nodes"):
            if n.get("id"): nozzle_owner[n.get("id")] = owner

    def scan_equipment(obj, parent_eq=None):
        cls = _cls(obj.get("type"))
        oid = obj.get("id")
        if cls in GROUPS: oid = parent_eq = None
        if cls in NOZZLE_CLASSES:
            if oid:
                own_nodes(obj, parent_eq or oid)
                if parent_eq:
                    nozzle_owner[oid] = parent_eq
                else:
                    orphan_nozzles.append((oid, cls, _data(obj)))
            return
        cur_eq = parent_eq
        if oid and cls not in ("Chamber", "TubeBundle", "Impeller", "Displacer", "MotorAsComponent",
                               "CombustionEngineAsComponent", "GearBox", "TransmissionSystem",
                               "AgitatorRotor", "CoolingTowerRotor", "CrusherElement", "DryingChamber",
                               "FilterUnit", "FilteringCentrifugeDrum", "GrindingElement", "HeatExchangerRotor",
                               "MixingElementAssembly", "PelletizerDisc", "Screw", "SedimentalCentrifugeDrum",
                               "SieveElement", "SprayNozzle", "BriquettingRoller", "ColumnPackingsArrangement",
                               "ColumnTraysArrangement"):
            d = _data(obj)
            if cls in CLASS_MAP and CLASS_MAP[cls][1] == "equipment":
                tag = d.get("TagName") or (
                    "".join(d.get(k, "") for k in ("TagNamePrefix", "TagNameSequenceNumber", "TagNameSuffix")) or None
                )
                if tag or parent_eq is None:
                    equipment[oid] = (cls, tag, d)
                    cur_eq = oid
            elif parent_eq is None and (d.get("TagName") or list(_children(obj, "Nozzles"))):
                unknown_counts[cls] += 1
                equipment[oid] = (cls, d.get("TagName") or None, d)
                cur_eq = oid
        if oid and cur_eq and cur_eq != oid: nozzle_owner[oid] = cur_eq          # a chamber or a tube bundle: a pipe to it is a pipe to the equipment
        for ch in obj:
            if ch.tag == "Components":
                for sub in ch:
                    if sub.tag == "Object":
                        scan_equipment(sub, cur_eq)

    for eq in _children(plant, "TaggedPlantItems"):
        scan_equipment(eq)

    for act in _children(plant, "ActuatingSystems"):
        anum = _data(act).get("ActuatingSystemNumber") or None
        for ovr in _children(act, "OperatedValveReference"):
            for vid in _refs(ovr).get("Valve", []):
                actuated_by[vid] = anum

    for pif in plant.iter("Object"):
        if _cls(pif.get("type")) == "ProcessInstrumentationFunction":
            num = _data(pif).get("ProcessInstrumentationFunctionNumber")
            if num:
                pif_tags.add(num)

    def read_opc(obj, seg_service):
        oid = obj.get("id")
        if not oid:
            return
        cls = _cls(obj.get("type"))
        d = _data(obj)
        flow = "in" if cls == "FlowInPipeOffPageConnector" else "out" if cls == "FlowOutPipeOffPageConnector" else None
        info = {
            "cls": cls, "flow": flow, "service": d.get("FluidCode") or seg_service,
            "num": d.get("PipeConnectorNumber") or "", "dwg": "", "ref_obj": None,
            "ref_num": "", "ref_dwg": "",
        }
        for cref in _children(obj, "ConnectorReference"):
            ccls = _cls(cref.get("type"))
            if ccls == "PipeOffPageConnectorObjectReference":
                r = _refs(cref).get("ReferencedConnector", [])
                if r:
                    info["ref_obj"] = r[0]
            elif ccls == "PipeOffPageConnectorReferenceByNumber":
                cd = _data(cref)
                info["ref_num"] = cd.get("ReferencedConnectorNumber") or ""
                info["ref_dwg"] = cd.get("ReferencedDrawingNumber") or ""
        opcs[oid] = info

    def walk_segment(seg, sys_line, sys_service):
        sd = _data(seg)
        line = sd.get("LineNumber") or sys_line
        seg_service = sd.get("FluidCode") or sys_service
        dual = not _one_way(sd.get("FlowDirection"))
        for item in _children(seg, "Items"):
            iid = item.get("id")
            if not iid:
                continue
            cls = _cls(item.get("type"))
            own_nodes(item, iid)
            if cls in OPC_CLASSES:
                read_opc(item, seg_service)
            elif cls in NOZZLE_CLASSES:
                orphan_nozzles.append((iid, cls, _data(item)))
            else:
                ncount = sum(1 for _ in _children(item, "Nodes"))
                items[iid] = (cls, _data(item), ncount, seg_service)
        seg_conns = list(_children(seg, "Connections"))
        for c in seg_conns:
            ccls = _cls(c.get("type"))
            if ccls not in CONN_CLASSES:
                continue
            cd, cr = _data(c), _refs(c)
            src = (cr.get("SourceItem") or cr.get("SourceNode") or [None])[0]
            tgt = (cr.get("TargetItem") or cr.get("TargetNode") or [None])[0]
            conns.append((c.get("id") or f"conn_{len(conns)}", src, tgt, cd.get("FluidCode") or seg_service, cd.get("LineNumber") or line, dual or not _one_way(cd.get("FlowDirection"))))
        if not seg_conns and not list(_children(seg, "Items")):
            sr = _refs(seg)
            src = (sr.get("SourceItem") or sr.get("SourceNode") or [None])[0]
            tgt = (sr.get("TargetItem") or sr.get("TargetNode") or [None])[0]
            if src or tgt:
                conns.append((seg.get("id") or f"seg_{len(conns)}", src, tgt, seg_service, line, dual))

    for pns in _children(plant, "PipingNetworkSystems"):
        pd = _data(pns)
        sys_line, sys_service = pd.get("LineNumber") or None, pd.get("FluidCode") or None
        for seg in _children(pns, "Segments"):
            walk_segment(seg, sys_line, sys_service)

    # Drop duplicate PipingComponentName/PositionNumber values so shared type codes (e.g. '73KH12') do not collide.
    raw_tags = {}
    for iid, (cls, d, _, _) in items.items():
        t = d.get("PipingComponentName") or (d.get("PositionNumber") if cls in RELIEF_TAG_CLASSES else None) or actuated_by.get(iid)
        if t:
            raw_tags[iid] = t
    tag_counts = collections.Counter(raw_tags.values())
    for t, n in sorted(tag_counts.items()):
        if n > 1:
            warnings.append(f"duplicate component name '{t}' on {n} items: left untagged to avoid collision")

    nodes = {}
    eq_tags = collections.Counter()
    for oid, (cls, tag, d) in equipment.items():
        if cls in CLASS_MAP and CLASS_MAP[cls][1] == "equipment":
            kind, role, ok = CLASS_MAP[cls][0], CLASS_MAP[cls][1], True
        else:
            kind, role, ok = f"unknown:{cls}", "boundary", False
        if tag:
            eq_tags[tag] += 1
        nodes[oid] = {"id": oid, "tag": tag, "kind": kind, "role": role, "closed": False, "ok": ok}
    for t, n in sorted(eq_tags.items()):
        if n > 1:
            warnings.append(f"duplicate equipment tag '{t}' on {n} items")

    for oid, cls, d in orphan_nozzles:
        warnings.append(f"nozzle '{oid}' ({cls}) has no parent equipment: treated as non-passing")
        nodes[oid] = {"id": oid, "tag": d.get("SubTagName") or None, "kind": "orphan_nozzle", "role": "boundary", "closed": False, "ok": False}

    untagged_relief = 0
    for iid, (cls, d, ncount, _) in items.items():
        kind, role, closed, pos_ok, stated = _resolve_component(cls, d, ncount, iid in actuated_by, unknown_counts, bare_operated)
        raw_t = raw_tags.get(iid)
        tag = raw_t if raw_t and tag_counts[raw_t] == 1 else None
        if role == "relief" and not tag:
            untagged_relief += 1
        if cls == "InlineMeasuringElement" and tag:
            inline_tags.add(tag)
        nodes[iid] = {"id": iid, "tag": tag, "kind": kind, "role": role, "closed": closed, "locked": _locked(d), "stated": stated, "ok": pos_ok and not kind.startswith("unknown:")}

    bare_op_count = sum(1 for x in bare_operated if x == "OperatedValve")
    if bare_op_count:
        warnings.append(f"OperatedValve ({bare_op_count}): generic class treated as powered valve (not manual isolation)")
    if "blind" in bare_operated:
        warnings.append(f"spectacle blind ({bare_operated.count('blind')}): the file does not say whether it is open or closed, read as open and not confirmed")
    for x in bare_operated:
        if x.startswith("pos:"):
            warnings.append(f"unrecognized valve position value {x[4:]!r}: marked unconfirmed")
    if untagged_relief:
        warnings.append(f"relief device without tag property ({untagged_relief}): PositionNumber/PipingComponentName absent")

    svc_fallback = {iid: info[3] for iid, info in items.items() if info[3]}
    edges = _build_edges_and_opcs(conns, opcs, nodes, nozzle_owner, svc_fallback, warnings)
    warnings.extend(_unknown_warning(unknown_counts))
    _prune_unused(nodes, edges, warnings)
    fill_service(nodes, edges)
    return {"nodes": nodes, "edges": edges, "off_pipe": {t for t in pif_tags if t not in inline_tags}, "warnings": warnings}


def _proteus_attrs(elem):
    """Attributes of an element: its own first, then the generic ones. DEXPI 1.3 writes 'TagNameAssignmentClass' for 'TagName'."""
    out = {k: v.strip() for k, v in elem.attrib.items()}
    for ch in elem:
        if ch.tag != "GenericAttributes": continue
        for ga in ch:
            name, val = ga.get("Name"), (ga.get("Value") or "").strip()
            if ga.tag != "GenericAttribute" or not name or not val: continue
            for k in (name, name.removesuffix("AssignmentClass").removesuffix("Specialization").removesuffix("Representation")):
                if not out.get(k): out[k] = val
    return out


ON_PIPE = ("PipingComponent", "PipeOffPageConnector", "PipeConnectorSymbol", "PropertyBreak", "Equipment")
ACTUATORS = ("Actuator", "ControlledActuator", "PositionerActuator", "Diaphragm", "Motor")


def _xy(elem):
    """Where an element is drawn, or None."""
    loc = elem if elem.tag == "Coordinate" else elem.find("Position/Location")
    try: return float(loc.get("X")), float(loc.get("Y"))
    except (AttributeError, TypeError, ValueError): return None


def _apart(p, q): return max(abs(p[0] - q[0]), abs(p[1] - q[1]))


def _read_proteus(root):
    """A PipingNetworkSegment holds the items on its pipe in the order they are drawn, and ONE Connection that names only its two ends."""
    warnings = [PROTEUS_WARN]
    nozzle_owner, equipment, items, opcs, actuated_by = {}, {}, {}, {}, {}
    raw_conns, loose, pif_tags, inline_tags, not_placed = [], [], set(), set(), 0
    unknown_counts, bare_operated, seen_ids = collections.Counter(), [], collections.Counter()
    spots, xs, flow_ends = collections.defaultdict(list), [], {}

    def segment(elem, line, svc, dual):
        """One pipe run: end, items in between, end."""
        nonlocal not_placed
        own = [c.get("ID") for c in elem if c.tag in ON_PIPE and c.get("ID")]
        conns = [c for c in elem if c.tag == "Connection"]
        name = elem.get("ID") or f"segment_{len(raw_conns)}"
        if len(conns) > 1:                                              # every pipe piece written out by itself
            named = set()
            for k, c in enumerate(conns):
                a = _proteus_attrs(c); ends = a.get("FromID") or None, a.get("ToID") or None; named |= set(ends)
                raw_conns.append((c.get("ID") or f"{name}.{k}", *ends, a.get("FluidCode") or svc, a.get("LineNumber") or line, dual or not _one_way(a.get("FlowDirection"))))
            not_placed += len(set(own) - named)
            return
        a = _proteus_attrs(conns[0]) if conns else {}
        src, tgt = a.get("FromID") or None, a.get("ToID") or None
        if not conns and len(own) < 2: return
        unsure = not conns or (src in own and own[0] != src) or (tgt in own and own[-1] != tgt) or (src == tgt and src is not None)
        if src == tgt: tgt = None
        for end, node, out in ((src, a.get("FromNode"), True), (tgt, a.get("ToNode"), False)):      # out of the inlet of a check valve, or into its outlet from another pipe
            f = flow_ends.get(end)
            if f and node and end not in own and f[0] != f[1] and node == f[0 if out else 1]: unsure = True
        chain = [src, *(i for i in own if i not in (src, tgt)), tgt]
        lines = [[q for q in (_xy(x) for x in c if x.tag == "Coordinate") if q] for c in elem if c.tag == "CenterLine"]
        lines = [c for c in lines if c]
        for k, (u, v) in enumerate(zip(chain, chain[1:])):
            cid = f"{name}.{k}"
            raw_conns.append([cid, u, v, a.get("FluidCode") or svc, a.get("LineNumber") or line, dual or unsure or not _one_way(a.get("FlowDirection"))])
            if lines and u is None and k == 0: loose.append((raw_conns[-1], 1, lines[0][0]))
            if lines and v is None and k == len(chain) - 2: loose.append((raw_conns[-1], 2, lines[-1][-1]))

    def walk(elem, up="", sys_line=None, sys_svc=None, parent_eq=None):
        tag = elem.tag
        if tag in ("ShapeCatalogue", "Presentation", "GenericAttributes") or not isinstance(tag, str): return       # the catalogue holds pictures of valves, not valves
        attrs = _proteus_attrs(elem)
        eid = attrs.get("ID")
        cls = attrs.get("ComponentClass") or ""
        cur_eq, cur_line, cur_svc = parent_eq, sys_line, sys_svc
        if eid and tag in ("Equipment", "Nozzle", *ON_PIPE): seen_ids[eid] += 1
        if eid and tag in ("Nozzle", *ON_PIPE):
            for q in (_xy(elem), *(_xy(n) for n in elem.iterfind("ConnectionPoints/Node"))):
                if q: spots[eid].append(q)
        if tag == "Equipment" and eid and up == "PipingComponent":
            return                                                      # an actuator or a spring, read with its valve
        elif tag == "Equipment" and eid and up != "PipingNetworkSegment":
            own = cls in CLASS_MAP and CLASS_MAP[cls][1] == "equipment"
            if parent_eq and not (own and attrs.get("TagName")): nozzle_owner[eid] = parent_eq       # a chamber or an impeller: a pipe to it is a pipe to the equipment
            else:
                equipment[eid] = (cls or "Equipment", attrs.get("TagName") or None, attrs)
                cur_eq = eid
        elif tag == "Nozzle" and eid:
            if parent_eq: nozzle_owner[eid] = parent_eq
            else:
                warnings.append(f"nozzle '{eid}' has no parent equipment: treated as non-passing")
                items[eid] = ("orphan_nozzle", attrs, 0, sys_svc)
        elif tag == "PipingNetworkSystem":
            cur_line = attrs.get("LineNumber") or attrs.get("TagName") or sys_line
            cur_svc = attrs.get("FluidCode") or sys_svc
        elif tag == "PipingNetworkSegment":
            cur_line = attrs.get("LineNumber") or sys_line
            cur_svc = attrs.get("FluidCode") or sys_svc
            both = _norm(attrs.get("DualFlow") or attrs.get("Dual_Flow") or "") in TRUE_VALS
            for ch in elem.iterfind("PipingComponent"):
                f = ch.find("ConnectionPoints")
                if CLASS_MAP.get(ch.get("ComponentClass"), "  ")[1] == "check" and f is not None: flow_ends[ch.get("ID")] = f.get("FlowIn"), f.get("FlowOut")
            runs.append((elem, cur_line, cur_svc, both or not _one_way(attrs.get("FlowDirection"))))
        elif tag in ("PipeOffPageConnector", "PipeConnectorSymbol") and eid:
            said = {(m[1] or m[2]) for m in (re.match(r"flow(in|out)|(in|out)(?:let|flow|coming|going|put)?$", _norm(x)) for x in (cls, attrs.get("FlowDirection", ""))) if m}
            flow = said.pop() if len(said) == 1 else None
            ref_obj, ref_num, ref_dwg = None, attrs.get("ReferencedConnectorNumber") or "", attrs.get("ReferencedDrawingNumber") or ""
            for ch in elem:
                if ch.tag == "Association" and "cross" in (ch.get("Type") or "").lower():
                    ref_obj = ch.get("ItemID")
                elif ch.tag == "CrossPageConnection":
                    ref_obj = ch.get("LinkedPersistentID") or ch.get("ItemID")
                    ref_num = ch.get("TagName") or ref_num
                    ref_dwg = ch.get("DrawingNumber") or ref_dwg
                elif ch.tag == "PipeOffPageConnectorReference":
                    d = _proteus_attrs(ch)
                    ref_num, ref_dwg = d.get("ReferencedConnectorNumber") or ref_num, d.get("ReferencedDrawingNumber") or ref_dwg
            opcs[eid] = {
                "cls": cls or tag, "flow": flow,
                "service": attrs.get("FluidCode") or cur_svc,
                "num": attrs.get("PipeConnectorNumber") or attrs.get("TagName") or "",
                "dwg": attrs.get("DrawingNumber") or "",
                "ref_obj": ref_obj, "ref_num": ref_num, "ref_dwg": ref_dwg,
            }
        elif tag == "PropertyBreak" and eid:
            items[eid] = ("PropertyBreak", {}, 2, cur_svc)
        elif tag in ("PipingComponent", "Equipment") and eid:
            items[eid] = (cls or tag, attrs, 2, cur_svc)
            if any(ch.tag in ("Equipment", "Component") and ch.get("ComponentClass") in ACTUATORS for ch in elem): actuated_by.setdefault(eid, None)
        elif tag == "ActuatingSystem":
            for ref in elem.iterfind("ActuatingSystemComponent/Association"):
                if _norm(ref.get("Type") or "") == "refersto" and ref.get("ItemID"): actuated_by[ref.get("ItemID")] = attrs.get("ActuatingSystemNumber") or None
        elif tag in ("ProcessInstrument", "ProcessInstrumentationFunction"):
            if attrs.get("TagName"): pif_tags.add(attrs["TagName"])
        elif tag == "Coordinate" and up == "CenterLine" and _xy(elem): xs.append(_xy(elem))
        for ch in elem:
            walk(ch, tag, cur_line, cur_svc, cur_eq)

    runs = []
    walk(root)
    for run in runs: segment(*run)

    # A file may leave out an end of a pipe. The pipe is still drawn up to it: join what lies at exactly the same place, not confirmed.
    if loose and xs:
        tol = 1e-3 * max(max(q[k] for q in xs) - min(q[k] for q in xs) for k in (0, 1))
        joined = 0
        for i, (conn, side, at) in enumerate(loose):
            if conn[side]: continue
            near = {n for n, qs in spots.items() if n not in conn and any(_apart(at, q) <= tol for q in qs)}
            other = [x for j, x in enumerate(loose) if j != i and x[0] is not conn and not x[0][x[1]] and _apart(at, x[2]) <= tol]
            if len(near) == 1: conn[side] = near.pop()
            elif not near and other:
                nid = f"_joint_{conn[0]}_{side}"
                items[nid] = ("PipeFitting", {}, 2, conn[3]); conn[side] = nid
                for x in other: x[0][x[1]], x[0][5] = nid, True
            else: continue
            conn[5] = True; joined += 1
        if joined: warnings.append(f"{joined} pipe end(s) are not written in the file and were joined by their place on the drawing: marked unconfirmed")
    raw_conns[:] = [tuple(c) for c in raw_conns]
    if not_placed: warnings.append(f"{not_placed} item(s) stand in a pipe segment but in none of its connections: left out of the pipe")

    for eid, n in sorted(seen_ids.items()):
        if n > 1:
            warnings.append(f"duplicate Proteus ID '{eid}' ({n} occurrences)")

    nodes, eq_tags = {}, collections.Counter()
    for eid, (cls, eq_tag, attrs) in equipment.items():
        if cls in CLASS_MAP and CLASS_MAP[cls][1] == "equipment":
            kind, role, ok = CLASS_MAP[cls][0], CLASS_MAP[cls][1], True
        else:
            unknown_counts[cls] += 1
            kind, role, ok = f"unknown:{cls}", "boundary", False
        if eq_tag:
            eq_tags[eq_tag] += 1
        nodes[eid] = {"id": eid, "tag": eq_tag, "kind": kind, "role": role, "closed": False, "ok": ok}
    for t, n in sorted(eq_tags.items()):
        if n > 1:
            warnings.append(f"duplicate equipment tag '{t}' on {n} items")

    raw_tags = {}
    for iid, (cls, d, _, _) in items.items():
        t = d.get("TagName") or d.get("PipingComponentName") or (d.get("PositionNumber") if cls in RELIEF_TAG_CLASSES else None) or actuated_by.get(iid) or d.get("Tag")
        if t and "?" not in t:                                          # "HV-?" is a tag that nobody has filled in
            raw_tags[iid] = t
    tag_counts = collections.Counter(raw_tags.values())
    for t, n in sorted(tag_counts.items()):
        if n > 1:
            warnings.append(f"duplicate component name '{t}' on {n} items: left untagged to avoid collision")

    for iid, (cls, d, ncount, _) in items.items():
        if cls == "orphan_nozzle":
            nodes[iid] = {"id": iid, "tag": d.get("TagName") or None, "kind": "orphan_nozzle", "role": "boundary", "closed": False, "ok": False}
            continue
        kind, role, closed, pos_ok, stated = _resolve_component(cls, d, ncount, iid in actuated_by, unknown_counts, bare_operated)
        rt = raw_tags.get(iid)
        t = rt if rt and tag_counts[rt] == 1 else None
        if cls in ("InlineMeasuringElement", "FlowElement") and t:
            inline_tags.add(t)
        nodes[iid] = {"id": iid, "tag": t, "kind": kind, "role": role, "closed": closed, "locked": _locked(d), "stated": stated, "ok": pos_ok and not kind.startswith("unknown:")}

    if "blind" in bare_operated:
        warnings.append(f"spectacle blind ({bare_operated.count('blind')}): the file does not say whether it is open or closed, read as open and not confirmed")
    for x in bare_operated:
        if x.startswith("pos:"):
            warnings.append(f"unrecognized valve position value {x[4:]!r}: marked unconfirmed")
    bare_op_count = sum(1 for x in bare_operated if x == "OperatedValve")
    if bare_op_count:
        warnings.append(f"OperatedValve ({bare_op_count}): generic class treated as powered valve (not manual isolation)")

    svc_fallback = {iid: info[3] for iid, info in items.items() if info[3]}
    edges = _build_edges_and_opcs(raw_conns, opcs, nodes, nozzle_owner, svc_fallback, warnings)
    warnings.extend(_unknown_warning(unknown_counts))
    _prune_unused(nodes, edges, warnings)
    fill_service(nodes, edges)
    return {"nodes": nodes, "edges": edges, "off_pipe": {t for t in pif_tags if t not in inline_tags}, "warnings": warnings}


def read_dexpi(path):
    """Parse a DEXPI 2.0.1 native XML or Proteus XML file into a neutral pid_rev graph."""
    p = pathlib.Path(path)
    root = ET.parse(p).getroot()
    for x in root.iter():
        if isinstance(x.tag, str): x.tag = _local(x.tag)         # the file may declare a namespace
    tag = root.tag
    if tag == "Model":
        return _read_dexpi2(root)
    if tag == "PlantModel":
        return _read_proteus(root)
    raise ValueError(f"{p}: unrecognized DEXPI XML root element <{tag}>")
