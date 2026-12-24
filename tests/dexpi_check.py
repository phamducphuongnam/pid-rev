# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Verification suite for pid_rev.dexpi: the drawn example, synthetic cases, and optional reference_pid.xml."""
import argparse
import json
import pathlib
import sys
import tempfile

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from pid_rev.compare import Net, compare
from pid_rev.dexpi import PROTEUS_WARN, read_dexpi
from pid_rev.graph import read_pidkg


def _relief_iso(g):
    net = Net(g)
    out = {}
    for nid, n in sorted(net.n.items()):
        if n["role"] == "equipment" and n["tag"]:
            sides = {side: net.relief(nid, conns)["state"] for side, conns in sorted(net.sides(nid).items())}
            iso_v, iso_g, iso_ok = net.isolation(nid)
            out[n["tag"]] = (sides, len(iso_v), len(iso_g), iso_ok)
    return out


def check_example(folder):
    """The DEXPI files of the example must tell the same as its graph.json files, apart from what that export leaves out."""
    print(f"=== Example: {folder} ===")
    j, x = [], []
    for name in ("rev_a", "rev_b"):
        g_json, g_dexpi = read_pidkg(json.loads((folder / (name + ".json")).read_text(encoding="utf-8"))), read_dexpi(folder / (name + ".xml"))
        # The export has no normal position and no tag of the relief valve
        assert not any(n["closed"] for n in g_dexpi["nodes"].values()) and "PSV-101" not in {n["tag"] for n in g_dexpi["nodes"].values()}
        for n in g_json["nodes"].values(): n["closed"] = False
        r_json, r_dexpi = _relief_iso(g_json), _relief_iso(g_dexpi)
        assert set(r_json) == set(r_dexpi) == {"C-101", "E-101A", "E-101B"}
        for tag in r_json: assert r_json[tag][:2] == r_dexpi[tag][:2], (name, tag, r_json[tag], r_dexpi[tag])
        assert not any("nozzle" in n["kind"] for n in g_dexpi["nodes"].values()), f"{name}: nozzle node leaked"
        j.append(g_json)
        x.append(g_dexpi)
    rj, rx = compare(*j), compare(*x)
    changes = lambda r: sorted((c["change"], c["kind"], tuple(c["line"])) for c in r["structure"])
    relief = lambda r: sorted((c["tag"], c["side"], c["old"], c["new"]) for c in r["relief"])
    assert changes(rj) == changes(rx) and len(changes(rx)) == 5, (changes(rj), changes(rx))
    assert relief(rj) == relief(rx) and [(t, o, n) for t, _, o, n in relief(rx)] == [("E-101A", "open", "blockable"), ("E-101B", "open", "blockable")], relief(rx)
    print("  PASS: example, revision A and B, and the comparison")


SYNTH_DEXPI2 = """<?xml version="1.0" encoding="UTF-8"?>
<Model name="synth" uri="urn:synth">
  <Object type="Core/EngineeringModel">
    <Components property="ConceptualModel">
      <Object type="Plant/PlantModel" id="PM1">
        <Components property="TaggedPlantItems">
          <Object type="Plant/ProcessEquipment.PressureVessel" id="V1">
            <Data property="TagName"><String>V-101</String></Data>
            <Components property="Nozzles">
              <Object type="Plant/ProcessEquipment.ProcessNozzle" id="N1"/>
              <Object type="Plant/ProcessEquipment.ProcessNozzle" id="N2"/>
              <Object type="Plant/ProcessEquipment.ProcessNozzle" id="N3"/>
              <Object type="Plant/ProcessEquipment.ProcessNozzle" id="N4"/>
            </Components>
          </Object>
          <Object type="Plant/ProcessEquipment.Tank" id="T1">
            <Data property="TagName"><String>T-201</String></Data>
            <Components property="Nozzles">
              <Object type="Plant/ProcessEquipment.ProcessNozzle" id="TN1"/>
            </Components>
          </Object>
          <Object type="Plant/ProcessEquipment.Tank" id="T2">
            <Data property="TagName"><String>T-202</String></Data>
            <Components property="Nozzles">
              <Object type="Plant/ProcessEquipment.ProcessNozzle" id="TN2"/>
            </Components>
          </Object>
        </Components>
        <Components property="PipingNetworkSystems">
          <Object type="Plant/Piping.PipingNetworkSystem" id="PNS1">
            <Data property="LineNumber"><String>L-100</String></Data>
            <Components property="Segments">
              <Object type="Plant/Piping.PipingNetworkSegment" id="SEG1">
                <Data property="FluidCode"><String>GAS</String></Data>
                <Components property="Items">
                  <Object type="Plant/Piping.GateValve" id="GV_NC">
                    <Data property="PipingComponentName"><String>HV-NC</String></Data>
                    <Data property="NormalPosition"><String>NC</String></Data>
                  </Object>
                  <Object type="Plant/Piping.SpringLoadedGlobeSafetyValve" id="PSV1">
                    <Data property="PositionNumber"><String>PSV-101</String></Data>
                  </Object>
                  <Object type="Plant/Piping.FlowOutPipeOffPageConnector" id="OPC_OUT1">
                    <Data property="PipeConnectorNumber"><String>C-1</String></Data>
                    <Components property="ConnectorReference">
                      <Object type="Plant/Piping.PipeOffPageConnectorObjectReference">
                        <References property="ReferencedConnector" objects="#OPC_IN1"/>
                      </Object>
                    </Components>
                  </Object>
                  <Object type="Plant/Piping.FlowInPipeOffPageConnector" id="OPC_IN1">
                    <Data property="PipeConnectorNumber"><String>C-1</String></Data>
                  </Object>
                  <Object type="Plant/Piping.FlowOutPipeOffPageConnector" id="OPC_LONELY"/>
                  <Object type="Plant/Piping.FlameArrestor" id="FA1"/>
                  <Object type="Plant/Piping.ExoticMysteryDevice" id="UNK1"/>
                  <Object type="Plant/Piping.ExoticMysteryDevice" id="UNK2"/>
                  <Object type="Plant/Piping.RuptureDisc" id="RD1">
                    <Data property="PositionNumber"><String>RD-201</String></Data>
                  </Object>
                </Components>
                <Components property="Connections">
                  <Object type="Plant/Piping.Pipe" id="P1">
                    <References property="SourceItem" objects="#N1"/>
                    <References property="TargetItem" objects="#GV_NC"/>
                  </Object>
                  <Object type="Plant/Piping.Pipe" id="P2">
                    <References property="SourceItem" objects="#GV_NC"/>
                    <References property="TargetItem" objects="#OPC_OUT1"/>
                  </Object>
                  <Object type="Plant/Piping.Pipe" id="P3">
                    <References property="SourceItem" objects="#OPC_IN1"/>
                    <References property="TargetItem" objects="#PSV1"/>
                  </Object>
                  <Object type="Plant/Piping.Pipe" id="P4">
                    <References property="SourceItem" objects="#N2"/>
                    <References property="TargetItem" objects="#OPC_LONELY"/>
                  </Object>
                  <Object type="Plant/Piping.Pipe" id="P5">
                    <References property="SourceItem" objects="#N3"/>
                    <References property="TargetItem" objects="#FA1"/>
                  </Object>
                  <Object type="Plant/Piping.Pipe" id="P6">
                    <References property="SourceItem" objects="#N4"/>
                    <References property="TargetItem" objects="#UNK1"/>
                  </Object>
                  <Object type="Plant/Piping.Pipe" id="P7">
                    <References property="SourceItem" objects="#TN1"/>
                    <References property="TargetItem" objects="#UNK2"/>
                  </Object>
                  <Object type="Plant/Piping.Pipe" id="P8">
                    <References property="SourceItem" objects="#UNK2"/>
                    <References property="TargetItem" objects="#RD1"/>
                  </Object>
                  <Object type="Plant/Piping.Pipe" id="P9">
                    <References property="SourceItem" objects="#TN2"/>
                    <References property="TargetItem" objects="#FA1"/>
                  </Object>
                </Components>
              </Object>
            </Components>
          </Object>
        </Components>
      </Object>
    </Components>
  </Object>
</Model>
"""

SYNTH_PROTEUS = """<?xml version="1.0" encoding="UTF-8"?>
<PlantModel xmlns="http://www.example.com/proteus">
  <Equipment ID="EQ1" ComponentClass="Vessel" TagName="V-10">
    <Nozzle ID="NZ1" ComponentClass="ProcessNozzle" SubTagName="N1"/>
    <Nozzle ID="NZ2" ComponentClass="ProcessNozzle" SubTagName="N2"/>
  </Equipment>
  <PipingNetworkSystem ID="SYS1" TagName="SYS-1">
    <GenericAttributes>
      <GenericAttribute Name="LineNumber" Value="LN-42"/>
      <GenericAttribute Name="FluidCode" Value="STM"/>
    </GenericAttributes>
    <PipingNetworkSegment ID="SG1">
      <PipingComponent ID="V1" ComponentClass="GateValve" TagName="HV-10">
        <GenericAttributes>
          <GenericAttribute Name="NormalPosition" Value="Closed"/>
        </GenericAttributes>
      </PipingComponent>
      <PipingComponent ID="RV1" ComponentClass="SafetyValve" TagName="PSV-10"/>
      <PipingComponent ID="MY1" ComponentClass="FutureWidget"/>
      <PipeOffPageConnector ID="OP1" ComponentClass="FlowOutPipeOffPageConnector" TagName="OFF-1"/>
      <PipeOffPageConnector ID="OP2" ComponentClass="FlowInPipeOffPageConnector" TagName="OFF-1"/>
      <PipeOffPageConnector ID="OP3" ComponentClass="FlowOutPipeOffPageConnector" TagName="OFF-UNPAIRED"/>
      <Connection FromID="NZ1" ToID="V1"/>
      <Connection FromID="V1" ToID="OP1"/>
      <Connection FromID="OP2" ToID="RV1"/>
      <Connection FromID="NZ2" ToID="MY1"/>
      <Connection FromID="MY1" ToID="OP3"/>
    </PipingNetworkSegment>
  </PipingNetworkSystem>
</PlantModel>
"""


# The way CAD systems really write it (DEXPI 1.2/1.3): one Connection per segment that names only the two ends; the items in between stand
# in the segment in the order they are drawn. Also: a catalogue of symbols, nested equipment parts, actuators, signal lines, open ends.
CAD_PROTEUS = """<?xml version="1.0" encoding="UTF-8"?>
<PlantModel>
  <ShapeCatalogue>
    <Equipment ID="S1" ComponentClass="Vessel" TagName="SYMBOL"><Nozzle ID="S2" ComponentClass="Nozzle"/></Equipment>
    <PipingComponent ID="S3" ComponentClass="GateValve" TagName="SYMBOL-V"/>
  </ShapeCatalogue>
  <Equipment ID="E1" ComponentClass="Vessel">
    <GenericAttributes><GenericAttribute Name="TagNameAssignmentClass" Value="V-20"/></GenericAttributes>
    <Equipment ID="E1C" ComponentClass="Chamber"><Nozzle ID="N1" ComponentClass="Nozzle"/></Equipment>
    <Nozzle ID="N2" ComponentClass="Nozzle"/>
  </Equipment>
  <PipingNetworkSystem ID="SYS">
    <GenericAttributes><GenericAttribute Name="LineNumberAssignmentClass" Value="4711"/></GenericAttributes>
    <PipingNetworkSegment ID="SG1">
      <CenterLine><Coordinate X="0" Y="0"/><Coordinate X="10" Y="0"/></CenterLine>
      <Connection FromID="N1" FromNode="1" ToID="T1" ToNode="1"/>
      <PipingComponent ID="A1" ComponentClass="BallValve"><GenericAttributes><GenericAttribute Name="PipingComponentNameAssignmentClass" Value="HV-1"/></GenericAttributes></PipingComponent>
      <PipingComponent ID="A2" ComponentClass="GlobeValve" TagName="FV-2"><Equipment ID="A2D" ComponentClass="Diaphragm"/></PipingComponent>
      <PipingComponent ID="A3" ComponentClass="GlobeValve" TagName="FV-3"/>
      <PropertyBreak ID="PB"/>
      <PipingComponent ID="T1" ComponentClass="PipeTee"/>
    </PipingNetworkSegment>
    <PipingNetworkSegment ID="SG2">
      <CenterLine><Coordinate X="10" Y="0"/><Coordinate X="10" Y="50"/></CenterLine>
      <Connection FromID="T1" ToID="R1"/>
      <PipingComponent ID="R1" ComponentClass="AngleSafetyValve" TagName="PSV-20"/>
    </PipingNetworkSegment>
    <PipingNetworkSegment ID="SG3">
      <CenterLine><Coordinate X="10" Y="0"/><Coordinate X="100" Y="0"/></CenterLine>
      <Connection FromID="T1" ToID=""/>
      <PipingComponent ID="A4" ComponentClass="GateValve" TagName="HV-4"/>
    </PipingNetworkSegment>
    <PipingNetworkSegment ID="SG4">
      <CenterLine><Coordinate X="100" Y="0"/><Coordinate X="200" Y="0"/></CenterLine>
      <Connection FromID="" ToID="OP"/>
      <PipeConnectorSymbol ID="OP" ComponentClass="FlowOutPipeConnectorSymbol"/>
    </PipingNetworkSegment>
  </PipingNetworkSystem>
  <ActuatingSystem ID="AS"><ActuatingSystemComponent ID="ASC"><Association Type="refers to" ItemID="A3"/></ActuatingSystemComponent></ActuatingSystem>
  <InformationFlow ID="IF"><Connection FromID="A3" ToID="E1"/></InformationFlow>
</PlantModel>
"""


def check_cad_proteus():
    with tempfile.TemporaryDirectory() as td:
        p = pathlib.Path(td) / "cad.xml"
        p.write_text(CAD_PROTEUS, encoding="utf-8")
        g = read_dexpi(p)
        N, pairs = g["nodes"], [(e["a"], e["b"]) for e in g["edges"]]
        assert not {"S1", "S2", "S3", "E1C", "A2D"} & set(N), sorted(N)                 # no symbol, no equipment part, no actuator
        assert N["E1"]["tag"] == "V-20" and N["A1"]["tag"] == "HV-1"
        for pair in (("E1", "A1"), ("A1", "A2"), ("A2", "A3"), ("A3", "PB"), ("PB", "T1"), ("T1", "R1"), ("T1", "A4")): assert pair in pairs, (pair, pairs)
        assert ("E1", "T1") not in pairs and ("A3", "E1") not in pairs                  # never past the valves, never along a signal line
        assert N["A2"]["role"] == "powered" and N["A3"]["role"] == "powered" and N["A1"]["role"] == "manual"
        assert {e["line"] for e in g["edges"]} == {"4711"}
        joint = [e for e in g["edges"] if e["b"].startswith("_joint_") or e["a"].startswith("_joint_")]
        assert len(joint) == 2 and not any(e["ok"] for e in joint), joint               # open ends at one place: joined, not confirmed
        assert any("joined by their place" in w for w in g["warnings"]), g["warnings"]
        net = Net(g)
        r = net.relief("E1", net.sides("E1")[""])
        assert r["device"] == "R1" and set(r["valves"]) >= {"A1", "A2", "A3"}, r
    print("  PASS: Proteus XML as CAD systems write it (valves inside a segment, symbols, actuators, open ends)")


def check_synthetic():
    print("\n=== Synthetic DEXPI 2.0.1 & Proteus tests ===")
    with tempfile.TemporaryDirectory() as td:
        p2 = pathlib.Path(td) / "synth.dexpi.xml"
        p2.write_text(SYNTH_DEXPI2, encoding="utf-8")
        g2 = read_dexpi(p2)
        net2 = Net(g2)
        assert g2["nodes"]["GV_NC"]["closed"] is True
        assert g2["nodes"]["OPC_OUT1"]["role"] == "pass" and g2["nodes"]["OPC_IN1"]["role"] == "pass"
        assert g2["nodes"]["OPC_LONELY"]["role"] == "boundary"
        assert g2["nodes"]["FA1"]["role"] == "pass"  # FlameArrestor is not relief
        assert g2["nodes"]["UNK1"]["role"] == "boundary" and g2["nodes"]["UNK1"]["ok"] is False
        assert any("ExoticMysteryDevice" in w and "(2)" in w for w in g2["warnings"]), g2["warnings"]
        assert not any("nozzle" in n["kind"] for n in g2["nodes"].values())
        # V-101 reaches PSV-101 across paired OPC_OUT1->OPC_IN1 through normally closed GV_NC => closed
        r_v1 = net2.relief("V1", net2.sides("V1")[""])
        assert r_v1["state"] == "closed" and g2["nodes"][r_v1["device"]]["tag"] == "PSV-101", r_v1
        # T-201 is blocked from RD-201 by unknown ExoticMysteryDevice => none, ok=False
        r_t1 = net2.relief("T1", net2.sides("T1")[""])
        assert r_t1["state"] == "none" and r_t1["ok"] is False, r_t1
        # T-202 only reaches FlameArrestor -> V-101 -> PSV-101 through NC valve (FlameArrestor itself is NOT relief)
        r_t2 = net2.relief("T2", net2.sides("T2")[""])
        assert r_t2["device"] != "FA1" and r_t2["state"] == "closed", r_t2
        assert all(e["service"] == "GAS" and e["line"] == "L-100" for e in g2["edges"])
        print("  PASS: synthetic DEXPI 2.0.1 (NC valve, OPC join/boundary, FlameArrestor, unknown class, nozzles)")

        pp = pathlib.Path(td) / "synth.proteus.xml"
        pp.write_text(SYNTH_PROTEUS, encoding="utf-8")
        gp = read_dexpi(pp)
        assert PROTEUS_WARN in gp["warnings"]
        assert any("FutureWidget" in w and "(1)" in w for w in gp["warnings"]), gp["warnings"]
        assert gp["nodes"]["V1"]["closed"] is True
        assert gp["nodes"]["OP1"]["role"] == "pass" and gp["nodes"]["OP2"]["role"] == "pass"
        assert gp["nodes"]["OP3"]["role"] == "boundary"
        assert gp["nodes"]["MY1"]["role"] == "boundary" and gp["nodes"]["MY1"]["ok"] is False
        assert not any("nozzle" in n["kind"] for n in gp["nodes"].values())
        netp = Net(gp)
        rp = netp.relief("EQ1", netp.sides("EQ1")[""])
        assert rp["state"] == "closed" and gp["nodes"][rp["device"]]["tag"] == "PSV-10", rp
        assert all(e["service"] == "STM" and e["line"] == "LN-42" for e in gp["edges"])
        print("  PASS: synthetic Proteus XML (warning, NC valve, OPC join/boundary, unknown class, nozzles, service/line)")

        # Extra edge cases: ReferenceByNumber, DualFlow, 3-port OperatedValve, bad NormalPosition, missing ref, LineBlind vs Spacer
        edge_xml = """<?xml version="1.0" encoding="UTF-8"?>
<Model name="edges" uri="urn:edges">
  <Object type="Core/EngineeringModel"><Components property="ConceptualModel">
    <Object type="Plant/PlantModel" id="PM">
      <Components property="TaggedPlantItems">
        <Object type="Plant/ProcessEquipment.Vessel" id="V1">
          <Data property="TagName"><String>V-1</String></Data>
          <Components property="Nozzles"><Object type="Plant/ProcessEquipment.ProcessNozzle" id="N1"/></Components>
        </Object>
      </Components>
      <Components property="PipingNetworkSystems">
        <Object type="Plant/Piping.PipingNetworkSystem" id="S1">
          <Data property="LineNumber"><String>L-9</String></Data>
          <Components property="Segments">
            <Object type="Plant/Piping.PipingNetworkSegment" id="SG1">
              <Data property="FluidCode"><String>AIR</String></Data>
              <Data property="FlowDirection"><DataReference data="Plant/Enumerations.PipingNetworkSegmentFlowClassification.DualFlowPipingNetworkSegment"/></Data>
              <Components property="Items">
                <Object type="Plant/Piping.FlowOutPipeOffPageConnector" id="OA">
                  <Data property="PipeConnectorNumber"><String>K1</String></Data>
                  <Components property="ConnectorReference">
                    <Object type="Plant/Piping.PipeOffPageConnectorReferenceByNumber">
                      <Data property="ReferencedConnectorNumber"><String>K2</String></Data>
                    </Object>
                  </Components>
                </Object>
                <Object type="Plant/Piping.FlowInPipeOffPageConnector" id="OB">
                  <Data property="PipeConnectorNumber"><String>K2</String></Data>
                </Object>
                <Object type="Plant/Piping.FlowOutPipeOffPageConnector" id="OC">
                  <Data property="PipeConnectorNumber"><String>K3</String></Data>
                  <Components property="ConnectorReference">
                    <Object type="Plant/Piping.PipeOffPageConnectorReferenceByNumber">
                      <Data property="ReferencedConnectorNumber"><String>K3</String></Data>
                      <Data property="ReferencedDrawingNumber"><String>OTHER_DWG</String></Data>
                    </Object>
                  </Components>
                </Object>
                <Object type="Plant/Piping.FlowInPipeOffPageConnector" id="OD">
                  <Data property="PipeConnectorNumber"><String>K3</String></Data>
                </Object>
                <Object type="Plant/Piping.OperatedValve" id="V3W">
                  <Data property="NumberOfPorts"><DataReference data="Plant/Enumerations.NumberOfPortsClassification.ThreePortValve"/></Data>
                </Object>
                <Object type="Plant/Piping.GateValve" id="G_BAD">
                  <Data property="NormalPosition"><String>Throttled</String></Data>
                </Object>
                <Object type="Plant/Piping.LineBlind" id="BL"/>
                <Object type="Plant/Piping.PipeFlangeSpacer" id="SP"/>
                <Object type="Plant/Piping.RuptureDisc" id="RD">
                  <Data property="PositionNumber"><String>RD-1</String></Data>
                </Object>
              </Components>
              <Components property="Connections">
                <Object type="Plant/Piping.Pipe" id="C1"><References property="SourceItem" objects="#N1"/><References property="TargetItem" objects="#V3W"/></Object>
                <Object type="Plant/Piping.Pipe" id="C2"><References property="SourceItem" objects="#V3W"/><References property="TargetItem" objects="#SP"/></Object>
                <Object type="Plant/Piping.Pipe" id="C3"><References property="SourceItem" objects="#SP"/><References property="TargetItem" objects="#OA"/></Object>
                <Object type="Plant/Piping.Pipe" id="C4"><References property="SourceItem" objects="#OB"/><References property="TargetItem" objects="#RD"/></Object>
                <Object type="Plant/Piping.Pipe" id="C5"><References property="SourceItem" objects="#V3W"/><References property="TargetItem" objects="#G_BAD"/></Object>
                <Object type="Plant/Piping.Pipe" id="C6"><References property="SourceItem" objects="#G_BAD"/><References property="TargetItem" objects="#BL"/></Object>
                <Object type="Plant/Piping.Pipe" id="C7"><References property="SourceItem" objects="#V3W"/><References property="TargetItem" objects="#DOES_NOT_EXIST"/></Object>
                <Object type="Plant/Piping.Pipe" id="C8"><References property="SourceItem" objects="#V3W"/><References property="TargetItem" objects="#OC"/></Object>
                <Object type="Plant/Piping.Pipe" id="C9"><References property="SourceItem" objects="#OD"/><References property="TargetItem" objects="#V3W"/></Object>
              </Components>
            </Object>
          </Components>
        </Object>
      </Components>
    </Object>
  </Components></Object>
</Model>
"""
        ep = pathlib.Path(td) / "edges.dexpi.xml"
        ep.write_text(edge_xml, encoding="utf-8")
        ge = read_dexpi(ep)
        assert ge["nodes"]["OA"]["role"] == "pass" and ge["nodes"]["OB"]["role"] == "pass"
        assert ge["nodes"]["OC"]["role"] == "boundary" and ge["nodes"]["OD"]["role"] == "boundary"
        assert ge["nodes"]["V3W"]["kind"] == "three_way_valve" and ge["nodes"]["V3W"]["role"] == "powered"
        assert ge["nodes"]["BL"]["closed"] is True and ge["nodes"]["SP"]["role"] == "pass"
        assert ge["nodes"]["G_BAD"]["ok"] is False and any("Throttled" in w for w in ge["warnings"])
        assert ge["nodes"]["_missing_DOES_NOT_EXIST"]["role"] == "boundary" and ge["nodes"]["_missing_DOES_NOT_EXIST"]["ok"] is False
        assert any(e["dir"] is False and e["ok"] is False for e in ge["edges"])
        # DualFlow makes C1..C7 undirected and ok=False
        assert not any(e["dir"] for e in ge["edges"] if e["a"] == "V1")
        print("  PASS: edge cases (ReferenceByNumber, DualFlow, 3-port OperatedValve, bad NormalPosition, LineBlind/Spacer, missing ref)")


def check_reference(ref_path):
    print(f"\n=== Official DEXPI reference_pid.xml: {ref_path} ===")
    g = read_dexpi(ref_path)
    eq = sorted((n["id"], n["tag"], n["kind"]) for n in g["nodes"].values() if n["role"] == "equipment")
    valves = sorted((n["id"], n["tag"], n["kind"], n["role"], n["closed"]) for n in g["nodes"].values() if n["role"] in ("manual", "powered", "check"))
    relief = sorted((n["id"], n["tag"], n["kind"]) for n in g["nodes"].values() if n["role"] == "relief")
    print(f"  Equipment ({len(eq)}): {eq}")
    print(f"  Valves ({len(valves)}):")
    for v in valves:
        print(f"    {v}")
    print(f"  Relief devices ({len(relief)}): {relief}")
    print(f"  Warnings ({len(g['warnings'])}):")
    for w in g["warnings"]:
        print(f"    - {w}")

    assert len(eq) == 5, eq
    assert {t for _, t, _ in eq} == {"H1007", "H1008", "P4711", "P4712", "T4750"}
    assert len(relief) == 1 and relief[0][1] == "SV 104.01", relief
    assert not any("nozzle" in n["kind"] for n in g["nodes"].values())
    assert g["nodes"]["BlindFlange1"]["closed"] is True and g["nodes"]["BlindFlange2"]["closed"] is True
    # FailAction (FailClose on GlobeValve1/2) must NOT set normally closed
    assert g["nodes"]["GlobeValve1"]["closed"] is False and g["nodes"]["GlobeValve1"]["role"] == "powered"
    assert g["nodes"]["GlobeValve2"]["closed"] is False and g["nodes"]["GlobeValve2"]["role"] == "powered"
    assert g["nodes"]["GlobeValve3"]["closed"] is False and g["nodes"]["GlobeValve3"]["role"] == "powered"
    assert g["nodes"]["SwingCheckValve1"]["role"] == "check"

    # Spot-check connections by hand against reference_pid.xml (nozzles resolve to equipment)
    edge_set = {(e["a"], e["b"], e["service"], e["line"]) for e in g["edges"]}
    expected = [
        # Pipe1: FlowInPipeOffPageConnector1 -> Nozzle1 (CentrifugalPump1 / P4711)
        ("FlowInPipeOffPageConnector1", "CentrifugalPump1", "MNb", "47121"),
        # Pipe2: Nozzle2 (P4711) -> Nozzle3 (PlateHeatExchanger1 / H1007)
        ("CentrifugalPump1", "PlateHeatExchanger1", "MNb", "47122"),
        # Pipe3/Pipe4: Nozzle4 (H1007) -> GlobeValve2 (HV4750.01) -> Nozzle5 (Tank1 / T4750)
        ("PlateHeatExchanger1", "GlobeValve2", "MNb", "47123"),
        ("GlobeValve2", "Tank1", "MNb", "47123"),
        # Pipe5/Pipe6: Nozzle6 (T4750) -> ButterflyValve1 -> SwingCheckValve1
        ("Tank1", "ButterflyValve1", "MNc", "47124"),
        ("ButterflyValve1", "SwingCheckValve1", "MNc", "47124"),
        # Pipe10/Pipe11: PipeTee1 -> SpringLoadedGlobeSafetyValve1 (SV 104.01) -> Nozzle8 (T4750)
        ("PipeTee1", "SpringLoadedGlobeSafetyValve1", "MNc", "47125"),
        ("SpringLoadedGlobeSafetyValve1", "Tank1", "MNc", "47125"),
        # Pipe16 + DirectPipingConnection: PipeTee3 -> BallValve3 -> BlindFlange1
        ("PipeTee3", "BallValve3", "MNc", "47126"),
        ("BallValve3", "BlindFlange1", "MNc", "47126"),
        # Pipe23/Pipe24: Nozzle11 (H1008) -> GlobeValve1 (PV4712.02) -> Nozzle12 (T4750)
        ("TubularHeatExchanger1", "GlobeValve1", "MNc", "47127"),
        ("GlobeValve1", "Tank1", "MNc", "47127"),
        # Pipe28: Nozzle16 (H1008) -> GlobeValve3 (TV4750.03)
        ("TubularHeatExchanger1", "GlobeValve3", "QSb", "47141"),
    ]
    for e in expected:
        assert e in edge_set, f"missing expected edge {e}"
    # Verify relief reachability: P4712 discharge reaches SV 104.01 inlet (open).
    # T4750 must NOT be treated as open-protected via SV 104.01 outlet (Nozzle8); it reaches SV 104.01 inlet only via GlobeValve1 + BallValve4 (blockable).
    net = Net(g)
    r_p4712 = net.relief("ReciprocatingPump1", net.sides("ReciprocatingPump1")["discharge"])
    assert r_p4712["state"] == "open" and r_p4712["device"] == "SpringLoadedGlobeSafetyValve1", r_p4712
    print(f"  P4712 discharge relief: {r_p4712}")
    print(f"  P4712 suction relief: {net.relief('ReciprocatingPump1', net.sides('ReciprocatingPump1')['suction'])}")
    for side, conns in sorted(net.sides("Tank1").items()):
        r_t = net.relief("Tank1", conns)
        assert r_t["state"] == "blockable" and r_t["valves"] == ["GlobeValve1", "BallValve4"], r_t
        print(f"  T4750 side={side!r} relief: {r_t}")
    for eid in ("PlateHeatExchanger1", "TubularHeatExchanger1", "CentrifugalPump1"):
        for side, conns in sorted(net.sides(eid).items()):
            print(f"  {g['nodes'][eid]['tag']} side={side!r} relief: {net.relief(eid, conns)}")
    print(f"  PASS: reference_pid.xml ({len(expected)} hand-checked edges verified)")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--ref", help="path to the official DEXPI 2.0.1 reference_pid.xml, which is not shipped here")
    args = ap.parse_args()
    check_example(ROOT / "examples")
    check_cad_proteus()
    check_synthetic()
    if args.ref:
        check_reference(args.ref)


if __name__ == "__main__":
    main()
