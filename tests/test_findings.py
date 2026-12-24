# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""One small drawing per rule: what must be reported, and what must stay silent.

A drawing is written as pipe runs, "V-1 > HV-1 > PSV-1 > FLARE". The first letters of a tag give the kind (see KINDS); "~name" is an item
without a tag; "!" after a name means drawn closed. SPEC changes single items or lines.
"""
import json
import pathlib
import random
import re
import sys
import tempfile
import time
import unittest

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from pid_rev import compare, load, read_pidkg
from pid_rev.report import html, lines

KINDS = {"V": "vessel", "P": "centrifugal_pump", "E": "heat_exchanger", "PSV": "relief_valve", "RD": "rupture_disc", "HV": "gate_valve", "CV": "check_valve", "FV": "control_valve",
         "BL": "spectacle_blind", "TV": "three_way_valve"}


def graph(*runs, services=None, items=None, flows=None, issues=(), sheets=()):
    """services: {pipe name: service}; items: {name: extra node fields}; flows: {(a, b): extra edge fields}"""
    nodes, edges = {}, []
    for run in runs:
        names = [x.strip() for x in run.split(">")]
        for x in names:
            shut, x = x.endswith("!"), x.rstrip("!")
            letters = re.match(r"~?([A-Z]*)", x).group(1)
            if x in nodes: continue
            if letters == "FLARE": n = {"type": "Boundary"}
            elif x.startswith("line") or letters not in KINDS: n = {"type": "PipeSegment", "attributes": {"service": (services or {}).get(x)}}
            else: n = {"type": "Equipment" if letters in "VPE" else "Component", "kind": KINDS[letters], "attributes": {"normal_position": "closed" if shut else "open"}}
            nodes[x] = {"id": x, "tag": None if x.startswith(("~", "line", "FLARE")) else x, "confidence": 0.9, **n, **(items or {}).get(x, {})}
        names = [x.rstrip("!") for x in names]
        edges += [{"source": a, "target": b, "type": "FLOWS_TO", "confidence": 0.9, "attributes": {"flow_direction": "shown"}, **(flows or {}).get((a, b), {})} for a, b in zip(names, names[1:])]
    return {"nodes": list(nodes.values()) + [{"id": s, "type": "Sheet"} for s in sheets], "edges": edges, "issues": list(issues)}


def result(old, new): return compare(read_pidkg(old), read_pidkg(new))


def relief(r): return {(x["tag"], x["side"]): (x["old"], x["new"]) for x in r["relief"]}


def urgent(r): return [x for _, rows in lines(r) for w, x in rows if w]


class ReliefDevices(unittest.TestCase):
    def test_every_closed_way_is_named(self):
        old = graph("V-1 > PSV-1 > FLARE", "V-1 > line2 > PSV-1")
        x = result(old, graph("V-1 > HV-1! > PSV-1 > FLARE", "V-1 > HV-2! > PSV-1", "V-1 > HV-3! > P-9"))["relief"][0]
        self.assertEqual((x["new"], sorted(x["valves"] + x["also_closed"])), ("closed", ["HV-1", "HV-2"]))        # HV-3 leads to no relief device
        self.assertLessEqual({"HV-1", "HV-2"}, set(x["marks"]["new"]))
        x = result(old, graph("V-1 > HV-1! > HV-2! > PSV-1 > FLARE"))["relief"][0]
        self.assertEqual((x["valves"], x["also_closed"]), (["HV-1", "HV-2"], []))                                  # one way, both on it

    BOTH = ("V-1 > PSV-1 > FLARE", "V-1 > PSV-2 > FLARE")

    def test_way_out_blocked(self):
        old = graph("V-1 > PSV-1 > FLARE")
        for valve, state in (("~HV", "blockable"), ("~HV!", "closed"), ("HV-9!", "closed"), ("~BL!", "closed")):
            r = result(old, graph("V-1 > PSV-1 > %s > FLARE" % valve))
            self.assertEqual([(x["tag"], x["old"], x["new"], x["worse"]) for x in r["discharge"]], [("PSV-1", "open", state, True)])

    def test_way_out_cut_while_the_flare_stays(self):
        r = result(graph("V-1 > PSV-1 > FLARE", "V-2 > PSV-2 > FLARE"), graph("V-1 > PSV-1", "V-2 > PSV-2 > FLARE"))
        self.assertEqual([(x["tag"], x["old"], x["new"]) for x in r["discharge"]], [("PSV-1", "open", "none")])

    def test_valve_between_disc_and_relief_valve(self):
        r = result(graph("V-1 > RD-1 > PSV-1 > FLARE"), graph("V-1 > RD-1 > ~HV! > PSV-1 > FLARE"))
        self.assertEqual([(x["tag"], x["new"]) for x in r["discharge"]], [("RD-1", "closed")])

    def test_way_out_behind_a_flare_drum(self):
        drum = {"V-9": {"kind": "knockout_drum"}, "V-8": {"kind": "header"}}
        old = graph("V-1 > PSV-1 > V-8 > V-9 > FLARE", "V-9 > P-9 > V-2", items=drum)
        r = result(old, graph("V-1 > PSV-1 > V-8 > V-9 > HV-9! > FLARE", "V-9 > P-9 > V-2", items=drum))
        self.assertEqual([(x["tag"], x["old"], x["new"], x["valves"], x["serves"], x["worse"]) for x in r["discharge"]], [("PSV-1", "open", "closed", ["HV-9"], ["V-1"], True)])
        r = result(old, graph("V-1 > PSV-1 > V-8 > V-9", "V-9 > P-9 > V-2", "V-3 > FLARE", items=drum))
        self.assertEqual([(x["tag"], x["old"], x["new"]) for x in r["discharge"]], [("PSV-1", "open", "none")])
        part = graph("V-1 > PSV-1 > V-9", items=drum)                       # the outlet of the drum is on another sheet, in both revisions
        self.assertFalse(result(part, part)["discharge"])
        self.assertEqual(result(part, graph("V-1 > PSV-1 > HV-1! > V-9", items=drum))["discharge"][0]["new"], "closed")

    def test_way_out_does_not_run_against_the_flow(self):
        r = result(graph("V-1 > PSV-1 > line1 > FLARE", "V-2 > line1"), graph("V-1 > PSV-1 > line1 > HV-1! > FLARE", "V-2 > line1"))
        self.assertEqual([(x["old"], x["new"]) for x in r["discharge"]], [("open", "closed")])

    def test_closed_outlet_where_none_was_drawn(self):
        r = result(graph("V-1 > PSV-1"), graph("V-1 > PSV-1 > HV-1! > FLARE"))
        self.assertTrue(r["discharge"][0]["worse"])

    def test_lock_removed(self):
        lock = lambda p, name="HV-1": graph("V-1 > %s > PSV-1 > FLARE" % name, items={name: {"attributes": {"normal_position": p}}})
        self.assertTrue(any("locked open" in x for x in urgent(result(lock("locked open"), lock("open")))))
        self.assertTrue(any("locked open" in x for x in urgent(result(lock("LO", "~HV"), lock("open", "~HV")))))
        self.assertFalse(urgent(result(lock("open"), lock("CSO"))))

    def test_thermal_relief_valve_is_a_relief_device(self):
        r = result(graph("P-1 > V-1"), graph("P-1 > V-1", "P-1 > PSV-7 > FLARE", items={"PSV-7": {"kind": "thermal_relief_valve"}}))
        self.assertEqual((relief(r)[("P-1", "discharge")], r["isolation"]), (("none", "open"), []))

    def test_new_positive_displacement_pump_without_relief(self):
        r = result(graph("V-1 > V-2"), graph("V-1 > V-2", "V-1 > P-1 > V-2", items={"P-1": {"kind": "positive_displacement_pump"}}))
        self.assertTrue(any(x.startswith("P-1 [discharge]") for x in urgent(r)))

    def test_one_of_two_devices_lost(self):
        r = result(graph(*self.BOTH), graph(self.BOTH[0]))
        self.assertEqual(r["relief"][0]["others"], [{"device": "PSV-2", "old": "open", "new": "none", "valves": []}])
        self.assertTrue(r["relief"][0]["worse"])

    def test_one_of_two_devices_shut_off(self):
        old = graph("V-1 > ~HVa > PSV-1 > FLARE", "V-1 > ~HVb > PSV-2 > FLARE")
        r = result(old, graph("V-1 > ~HVa > PSV-1 > FLARE", "V-1 > ~HVb! > PSV-2 > FLARE"))
        self.assertEqual(r["relief"][0]["others"], [{"device": "PSV-2", "old": "blockable", "new": "closed", "valves": ["untagged gate valve [PSV-2 | V-1]"]}])

    def test_check_valve_turned_on_the_spare_branch(self):
        r = result(graph("V-1 > PSV-1", "V-1 > ~CV > PSV-2"), graph("V-1 > PSV-1", "~CV > V-1", "PSV-2 > ~CV"))
        self.assertEqual(r["relief"][0]["others"][0]["device"], "PSV-2")

    def test_outlet_is_no_protection(self):
        r = result(graph("V-1 > PSV-1", "PSV-2 > V-1"), graph("V-1 > PSV-1"))
        self.assertEqual(r["relief"], [])

    def test_new_device_with_a_closed_way_out(self):
        r = result(graph("V-1 > PSV-1 > FLARE"), graph("V-1 > PSV-1 > FLARE", "V-1 > PSV-2 > ~HV! > FLARE"))
        self.assertEqual([(x["tag"], x["old"], x["new"]) for x in r["discharge"]], [("PSV-2", None, "closed")])

    def test_item_reached_by_its_other_side_first(self):
        s = {"lineA": "water", "lineB": "process", "lineC": "process"}
        runs = ("V-1 > lineA > E-1", "V-1 > lineB > line1 > line2 > E-1 > lineC > PSV-1")
        r = result(graph(*runs, services=s), graph(*runs, services=s, items={"PSV-1": {"kind": "gate_valve"}}))
        self.assertIn(("V-1", ""), relief(r))

    def test_side_with_its_only_device_gone(self):
        self.assertEqual(relief(result(graph("V-1 > PSV-1 > FLARE", "V-2 > V-3"), graph("V-2 > V-3", items={"V-1": {}}) | {"nodes": graph("V-1", "V-2 > V-3")["nodes"]})), {("V-1", ""): ("open", "none")})
        self.assertEqual(relief(result(graph("V-2 > P-1 > PSV-1"), graph("V-2 > P-1"))), {("P-1", "discharge"): ("open", "none")})

    def test_side_renamed(self):
        old = graph("V-1 > lineA > E-1 > lineB > PSV-1", "V-1 > PSV-2", services={"lineA": "cooling water", "lineB": "cooling water"})
        new = graph("V-1 > lineA > E-1", "V-1 > PSV-2", services={"lineA": "CW"})
        self.assertIn(("E-1", "CW"), relief(result(old, new)))

    def test_valve_beside_an_exchanger_keeps_the_service(self):
        s = {"lineA": "process", "lineB": "process"}
        r = result(graph("V-1 > lineA > E-1 > lineB > PSV-1", services=s), graph("V-1 > lineA > E-1 > HV-1 > lineB > PSV-1", services=s))
        self.assertEqual(relief(r), {("V-1", ""): ("open", "blockable"), ("E-1", "process"): ("open", "blockable")})

    def test_unconfirmed_bypass_does_not_hide_a_closed_valve(self):
        r = result(graph("V-1 > PSV-1"), graph("V-1 > ~HV! > PSV-1", "V-1 > PSV-1", flows={("V-1", "PSV-1"): {"confidence": 0.3}}))
        self.assertEqual((r["relief"][0]["if_unconfirmed_is_wrong"], r["relief"][0]["sure"]), ("closed", False))

    def test_path_through_many_valves_lost(self):
        r = result(graph("V-1 > ~HVa > ~HVb > ~HVc > ~HVd > PSV-1"), graph("V-1 > ~HVa > ~HVb > ~HVc > ~HVd"))
        self.assertTrue(any("no relief path left" in x for x in urgent(r)))

    def test_new_and_renumbered_equipment(self):
        r = result(graph("V-1 > V-9", "V-1 > PSV-1"), graph("V-2 > V-9", "V-2 > ~HV! > PSV-2"))
        self.assertEqual([(x["tag"], x["new"]) for x in r["new_items"]], [("V-2", "closed")])
        self.assertTrue(any("V-2" in x for x in urgent(r)))

    def test_new_equipment_on_an_unconfirmed_path_is_not_silent(self):
        old, runs = graph("V-1 > PSV-9 > FLARE"), ("V-1 > PSV-9 > FLARE", "V-2 > PSV-1 > FLARE")
        for edge in ({"attributes": {"flow_direction": "unknown"}}, {"confidence": 0.2}):
            r = result(old, graph(*runs, flows={("V-2", "PSV-1"): edge}))
            self.assertEqual([(x["tag"], x["why"]) for x in r["not_checked"]], [("V-2", "unconfirmed_path")])
        r = result(old, graph(*runs))
        self.assertEqual((r["new_items"], r["not_checked"]), ([], []))

    def test_new_relief_device_with_an_unconfirmed_way_out_is_not_silent(self):
        old, runs = graph("V-1 > PSV-9 > FLARE"), ("V-1 > PSV-9 > FLARE", "V-1 > PSV-1 > FLARE")
        r = result(old, graph(*runs, flows={("PSV-1", "FLARE"): {"confidence": 0.2}}))
        self.assertEqual([(x["tag"], x["why"]) for x in r["not_checked"]], [("PSV-1", "unconfirmed_out")])
        self.assertEqual(result(old, graph(*runs))["not_checked"], [])

    def test_an_unconfirmed_line_does_not_hide_a_closed_valve_on_a_new_item(self):
        old, weak = graph("V-1 > PSV-9 > FLARE"), {"confidence": 0.2}
        r = result(old, graph("V-1 > PSV-9 > FLARE", "V-2 > ~HV! > PSV-1 > FLARE", "V-2 > PSV-1", flows={("V-2", "PSV-1"): weak}))
        self.assertEqual([(x["tag"], x["new"], x["if_unconfirmed_is_wrong"]) for x in r["new_items"]], [("V-2", "open", "closed")])
        self.assertTrue(any("V-2" in x and "confirmed lines only" in x for x in urgent(r)))
        r = result(old, graph("V-1 > PSV-9 > FLARE", "V-1 > PSV-1 > ~HV! > FLARE", "PSV-1 > FLARE", flows={("PSV-1", "FLARE"): weak}))
        self.assertEqual([(x["tag"], x["new"], x["if_unconfirmed_is_wrong"], x["worse"]) for x in r["discharge"]], [("PSV-1", "open", "closed", True)])

    def test_a_pdf_is_refused_in_plain_words(self):
        with self.assertRaisesRegex(ValueError, "DEXPI XML"): load("drawing.PDF")

    def test_pump_suction_of_a_new_pump_is_no_finding(self):
        r = result(graph("V-1 > V-2"), graph("V-1 > V-2", "V-1 > P-1 > PSV-1"))
        self.assertEqual(r["new_items"], [])


class Drawing(unittest.TestCase):
    def test_position_of_an_untagged_valve(self):
        for old, new in (("~HV!", "~HV"), ("~HV", "~HV!"), ("~BL", "~BL!")):
            r = result(graph("V-1 > %s > V-2" % old), graph("V-1 > %s > V-2" % new))
            self.assertEqual([(x["change"], x["new"]) for x in r["structure"]], [("untagged valve position", "closed" if new.endswith("!") else "open")])

    def test_position_words(self):
        for word, closed, ok in (("NC", True, True), ("Locked Closed", True, True), ("car-sealed-open", False, True), ("half", False, False), (None, False, True)):
            g = read_pidkg(graph("V-1 > HV-1 > V-2", items={"HV-1": {"attributes": {"normal_position": word}}}))
            self.assertEqual((g["nodes"]["HV-1"]["closed"], g["nodes"]["HV-1"]["ok"], len(g["warnings"])), (closed, ok, int(not ok)))

    def test_valve_kinds_under_other_names(self):
        g = read_pidkg(graph("V-1 > CV-1 > PSV-1 > HV-1 > FLARE", items={"CV-1": {"kind": "swing_check_valve"}, "PSV-1": {"kind": "safety_relief_valve"}, "HV-1": {"kind": "odd_valve"}}))
        self.assertEqual([g["nodes"][x]["role"] for x in ("CV-1", "PSV-1", "HV-1")], ["check", "relief", "powered"])
        self.assertEqual(len(g["warnings"]), 1)

    def test_same_tag_twice(self):
        two = {"~Va": {"tag": "V-1"}, "~Vb": {"tag": "V-1"}}
        r = result(graph("~Va > PSV-1 > FLARE", "~Vb > PSV-2 > FLARE", items=two), graph("~Va > PSV-1 > FLARE", "~Vb > ~HV! > PSV-2 > FLARE", items=two))
        self.assertEqual(relief(r), {("V-1 (2)", ""): ("open", "closed")})
        self.assertTrue(r["warnings"]["old"])

    def test_valve_moved_to_another_branch(self):
        r = result(graph("V-1 > ~HV > line > V-2", "line > V-3"), graph("V-1 > line > ~HV > V-2", "line > V-3"))
        self.assertEqual(sorted(x["change"] for x in r["structure"]), ["untagged valve added", "untagged valve removed"])

    def test_instrument_tag_does_not_hide_a_removed_valve(self):
        g = graph("V-1 > V-2")
        g["nodes"].append({"id": "x", "type": "Instrument", "tag": "HV-1"})
        self.assertIn(("removed", "HV-1"), [(x["change"], x.get("tag")) for x in result(graph("V-1 > HV-1 > V-2"), g)["structure"]])

    def test_missing_sheet_and_nothing_in_common(self):
        r = result(graph("V-1 > V-2", sheets=("SHEET:1", "SHEET:2")), graph("V-1 > V-2", sheets=("SHEET:1",)))
        self.assertIn("2 sheet(s), the new one 1", r["warnings"]["new"][0])
        self.assertFalse(result(graph("V-1 > V-2", sheets=("SHEET:1",)), graph("V-1 > V-2", sheets=("SHEET:PID-1",)))["warnings"]["new"])
        self.assertEqual(result(graph("V-1 > V-2"), graph("V-8 > V-9 > P-1"))["not_checked"][-1]["why"], "nothing_in_common")


class Isolation(unittest.TestCase):
    def test_second_open_end(self):
        r = result(graph("V-1 > line1", "V-1 > V-2"), graph("V-1 > line1", "V-1 > line2", "V-1 > V-2"))
        self.assertEqual([(x["tag"], x["open_new"], x["sure"]) for x in r["isolation"]], [("V-1", ["pipe segment"], False)])

    def test_unconfirmed_valve(self):
        r = result(graph("V-1 > V-2"), graph("V-1 > HV-1 > V-2", items={"HV-1": {"confidence": 0.1}}))
        self.assertFalse(r["isolation"][0]["sure"])

    def test_blind_replaced_by_a_valve(self):
        r = result(graph("V-1 > ~BL > V-2"), graph("V-1 > ~HV > V-2"))
        self.assertEqual({(x["tag"], x["blind_lost"], x["worse"]) for x in r["isolation"]}, {("V-1", True, True), ("V-2", True, True)})


class Reading(unittest.TestCase):
    def test_unknown_direction_is_never_confirmed(self):
        g = read_pidkg(graph("V-1 > PSV-1", flows={("V-1", "PSV-1"): {"attributes": {"flow_direction": "unknown"}}}))
        self.assertEqual((g["edges"][0]["dir"], g["edges"][0]["ok"]), (False, False))

    def test_empty_fields(self):
        g = graph("V-1 > HV-1 > V-2", items={"V-1": {"confidence": None, "attributes": None}}, flows={("V-1", "HV-1"): {"confidence": None, "attributes": None}}, issues=[{"severity": "critical", "message": None}])
        html(result(g, g))
        self.assertEqual(len(read_pidkg(g)["warnings"]), 1)
        compare({"nodes": {}, "edges": []}, {"nodes": {}, "edges": []})

    def test_files_that_are_not_a_graph(self):
        with tempfile.TemporaryDirectory() as d:
            f = pathlib.Path(d, "x.json")
            for x in ([], {}, {"nodes": 1, "edges": 2}, {"nodes": [1], "edges": []}, {"nodes": [{"id": "a"}], "edges": []}):
                f.write_text(json.dumps(x), encoding="utf-8")
                self.assertRaises(ValueError, load, f)

    def test_order_of_the_file_does_not_matter(self):
        g = graph("V-1 > PSV-1", "V-1 > PSV-2", flows={("V-1", "PSV-1"): {"confidence": 0.5}})
        turned = {**g, "edges": g["edges"][::-1], "nodes": g["nodes"][::-1]}
        r = result(g, turned)
        self.assertFalse(r["structure"] or r["relief"] or r["discharge"] or r["isolation"])


class Wording(unittest.TestCase):
    def test_every_state_has_words_in_both_languages_and_tags_stay_as_printed(self):
        ways = ("V-1 > PSV-1 > FLARE", "V-1 > HV-lost > PSV-1 > HV-2 > FLARE", "V-1 > HV-lost! > PSV-1 > HV-2! > FLARE", "V-1 > HV-lost", "V-1 > PSV-1 > FLARE")
        for a in ways:
            for b in ways:
                for lang in ("en", "vi"):
                    r = result(graph(a, "V-1 > V-3"), graph(b, "V-1 > V-3"))
                    page = html(r, lang)
                    self.assertNotIn("None", page)
                    self.assertNotIn("HV-m", page)
        self.assertIn("HV-lost", html(result(graph(ways[0]), graph(ways[1])), "vi"))

    def test_long_warning_list_says_how_many_are_left_out(self):
        g = graph("V-1 > V-2", issues=[{"severity": "warning", "message": "w%d" % k} for k in range(15)])
        self.assertIn("... and 5 more", [x for _, rows in lines(result(g, graph("V-1 > V-2"))) for _, x in rows])


class Blinds(unittest.TestCase):
    def one(self, kind):
        a = {"HV-1": {"kind": kind, "attributes": {}}}
        return read_pidkg(graph("V-1 > HV-1 > V-2", items=a))

    def test_position_not_drawn(self):
        for kind in ("spade", "blind", "line_blind", "blind_flange"):
            n = self.one(kind)["nodes"]["HV-1"]
            self.assertEqual((n["role"], n["closed"], n["ok"]), ("manual", True, True))
        g = self.one("spectacle_blind")
        self.assertEqual((g["nodes"]["HV-1"]["closed"], g["nodes"]["HV-1"]["ok"], len(g["warnings"])), (False, False, 1))


WEAK = {"confidence": 0.5}


def said(r, lang="en"): return [("! " if u else "") + x for _, rows in lines(r, lang) for u, x in rows]


class DirectionAndLineNumber(unittest.TestCase):
    """Neither changes what is joined to what, so the other findings stay silent."""

    def test_check_valve_turned_around(self):
        for name in ("~CV", "CV-1"):
            r = result(graph("V-1 > %s > V-2" % name), graph("V-2 > %s > V-1" % name))
            self.assertEqual([(x["change"], w) for x, w in zip(r["structure"], [bool(urgent(r))])], [("turned around", True)], name)
            self.assertIn("đảo chiều", " ".join(said(r, "vi")))

    def test_direction_not_drawn_or_not_changed(self):
        loose = {e: {"attributes": {"flow_direction": "unknown"}} for e in (("V-2", "~CV"), ("~CV", "V-1"))}
        old = graph("V-1 > ~CV > V-2")
        self.assertEqual(result(old, old)["structure"], [])
        self.assertEqual(result(old, graph("V-2 > ~CV > V-1", flows=loose))["structure"], [])

    def test_one_of_two_alike_turned_around(self):
        r = result(graph("V-1 > ~CV > V-2", "V-1 > ~CV2 > V-2"), graph("V-1 > ~CV > V-2", "V-2 > ~CV2 > V-1"))
        self.assertEqual([x["change"] for x in r["structure"]], ["turned around"])

    def test_line_number_beside_a_relief_valve(self):
        on = lambda n: {("V-1", "PSV-1"): {"attributes": {"flow_direction": "shown", "line_number": n}}}
        run = "V-1 > PSV-1 > FLARE"
        r = result(graph(run, flows=on('6"-P5')), graph(run, flows=on('1"-P5')))
        self.assertEqual([(x["change"], x["old"], x["new"], x["relief_device"]) for x in r["structure"]], [("line number", ['6"-P5'], ['1"-P5'], ["PSV-1"])])
        self.assertTrue(urgent(r))
        self.assertEqual(result(graph(run, flows=on('6"-P5')), graph(run, flows=on('6" - p5')))["structure"], [])      # spelling only
        self.assertEqual(result(graph(run, flows=on('6"-P5')), graph(run, flows=on(None)))["structure"], [])          # not printed: nothing to compare

    def test_line_number_is_told_once(self):
        line = lambda n: {e: {"attributes": {"flow_direction": "shown", "line_number": n}} for e in (("V-1", "HV-1"), ("HV-1", "HV-2"), ("HV-2", "V-2"))}
        run = "V-1 > HV-1 > HV-2 > V-2"
        r = result(graph(run, flows=line("A")), graph(run, flows=line("B")))
        self.assertEqual([x["change"] for x in r["structure"]], ["line number"])
        self.assertFalse(urgent(r))


class Unconfirmed(unittest.TestCase):
    """What was read with low confidence may add a warning. It must not hide a confirmed one."""

    def test_unconfirmed_device_hides_nothing(self):
        r = result(graph("V-1 > V-2 > PSV-1 > FLARE"), graph("V-1 > V-2 > HV-1! > PSV-1 > FLARE", "V-1 > PSV-2 > FLARE", items={"PSV-2": WEAK}))
        self.assertEqual({x["tag"]: x["if_unconfirmed_is_wrong"] for x in r["relief"]}, {"V-1": "closed", "V-2": "closed"})
        self.assertTrue(all(x["worse"] for x in r["relief"]))

    def test_unconfirmed_bypass_that_looks_better(self):
        r = result(graph("V-1 > HV-1 > PSV-1 > FLARE"), graph("V-1 > HV-1! > PSV-1 > FLARE", "V-1 > PSV-1", flows={("V-1", "PSV-1"): WEAK}))
        self.assertEqual([(x["new"], x["if_unconfirmed_is_wrong"], x["worse"]) for x in r["relief"]], [("open", "closed", True)])

    def test_unconfirmed_bypass_on_a_spare_device(self):
        old = graph("V-1 > PSV-1 > FLARE", "V-1 > PSV-2 > FLARE")
        new = graph("V-1 > PSV-1 > FLARE", "V-1 > HV-2! > PSV-2 > FLARE", "V-1 > PSV-2", flows={("V-1", "PSV-2"): WEAK})
        r = result(old, new)
        self.assertEqual([(o["device"], o["new"], o["confirmed_only"]) for o in r["relief"][0]["others"]], [("PSV-2", "closed", True)])
        self.assertIn("on confirmed lines (HV-2)", said(r)[0])

    def test_unconfirmed_bypass_on_the_way_out(self):
        r = result(graph("V-1 > PSV-1 > FLARE"), graph("V-1 > PSV-1 > HV-1! > FLARE", "PSV-1 > FLARE", flows={("PSV-1", "FLARE"): WEAK}))
        self.assertEqual([(x["tag"], x["new"], x["if_unconfirmed_is_wrong"], x["worse"]) for x in r["discharge"]], [("PSV-1", "open", "closed", True)])

    def test_way_out_now_leaves_the_drawing(self):
        r = result(graph("V-1 > PSV-1 > FLARE"), graph("V-1 > PSV-1 > line1"))
        self.assertEqual([(x["tag"], x["why"]) for x in r["not_checked"] if x["why"] == "unconfirmed_out"], [("PSV-1", "unconfirmed_out")])

    def test_same_doubt_in_both_is_silent(self):
        g = graph("V-1 > HV-1! > PSV-1 > FLARE", "V-1 > PSV-1", flows={("V-1", "PSV-1"): WEAK})
        r = result(g, g)
        self.assertEqual([k for k, v in r.items() if k not in ("warnings", "drawings") and v], [])


class SamePlace(unittest.TestCase):
    """Items without a tag are recognised by their place."""

    def test_outlet_of_untagged_device_cut(self):
        r = result(graph("V-1 > ~PSV > FLARE"), graph("V-1 > ~PSV"))
        self.assertEqual([(x["old"], x["new"], x["worse"]) for x in r["discharge"]], [("open", "none", True)])
        self.assertEqual(r["relief"], [])

    def test_second_untagged_device_with_a_closed_way_out(self):
        r = result(graph("V-1 > ~PSVa > FLARE"), graph("V-1 > ~PSVa > FLARE", "V-1 > ~PSVb > HV-1! > FLARE"))
        self.assertEqual([(x["old"], x["new"], x["worse"]) for x in r["discharge"]], [(None, "closed", True)])

    def test_new_device_behind_an_open_valve(self):
        r = result(graph("V-1 > PSV-1 > FLARE"), graph("V-1 > PSV-1 > FLARE", "V-1 > PSV-2 > HV-1 > FLARE"))
        self.assertEqual([(x["tag"], x["new"], x["worse"]) for x in r["discharge"]], [("PSV-2", "blockable", False)])

    def test_position_changed_while_a_twin_is_added(self):
        for old, new, was, now in (("~HVa!", "~HVa > ~HVb", "closed", "open"), ("~HVa", "~HVa! > ~HVb!", "open", "closed")):
            r = result(graph("V-1 > %s > V-2" % old), graph("V-1 > %s > V-2" % new))
            self.assertIn((was, now), [(x["old"], x["new"]) for x in r["structure"] if x["change"] == "untagged valve position"])

    def test_bypass_tees_moved_onto_the_nozzles(self):
        r = result(graph("V-1 > line1 > ~HVa > line2 > V-2", "line1 > ~HVb > line2"), graph("V-1 > ~HVa > V-2", "V-1 > ~HVb > V-2"))
        self.assertEqual((r["isolation"], r["structure"]), ([], []))

    def test_real_tag_that_looks_like_a_repeated_one(self):
        items = {"V-8": {"tag": "V-1"}, "V-9": {"tag": "V-1 (2)"}}
        r = result(graph("V-1 > PSV-1 > FLARE", "V-8 > PSV-2 > FLARE", "V-9 > PSV-3 > FLARE", items=items),
                   graph("V-1 > PSV-1 > FLARE", "V-8 > PSV-2 > FLARE", "V-9 > HV-1! > PSV-3 > FLARE", items=items))
        self.assertEqual([(x["tag"], x["new"]) for x in r["relief"]], [("V-1 (2)", "closed")])

    def test_one_of_two_sides_lost(self):
        old = graph("E-1 > lineA > V-1 > PSV-1 > FLARE", "E-1 > lineB > V-2 > PSV-2 > FLARE", services={"lineA": "A", "lineB": "B"})
        new = graph("E-1 > lineC > V-2 > PSV-2 > FLARE", "V-1 > PSV-1 > FLARE", services={"lineC": "C"})
        self.assertEqual(relief(result(old, new)), {("E-1", "A"): ("open", "none")})


class Findings(unittest.TestCase):
    def test_blind_becomes_a_valve_under_the_same_tag(self):
        r = result(graph("V-1 > BL-1! > V-2"), graph("V-1 > BL-1! > V-2", items={"BL-1": {"kind": "gate_valve"}}))
        self.assertEqual([(x["tag"], x["blind_lost"], x["worse"]) for x in r["isolation"]], [("V-1", True, True), ("V-2", True, True)])

    def test_far_device_shut_off(self):
        self.assertIn("! V-1: before: relief path passes valves that can be shut; now: relief path passes a valve drawn closed; valves on the path to PSV-1: HV-1; HV-2; HV-3; HV-4",
                      said(result(graph("V-1 > HV-1 > HV-2 > HV-3 > HV-4 > PSV-1 > FLARE"), graph("V-1 > HV-1! > HV-2 > HV-3 > HV-4 > PSV-1 > FLARE"))))

    def test_new_vessel_without_relief_path(self):
        r = result(graph("V-1 > PSV-1 > FLARE"), graph("V-1 > PSV-1 > FLARE", "V-2"))
        self.assertIn("! V-2: new on the drawing; no relief path found on the drawing", said(r))

    def test_relief_valve_drawn_normally_closed(self):
        r = result(graph("V-1 > PSV-1 > FLARE"), graph("V-1 > PSV-1! > FLARE"))
        self.assertEqual(r["structure"], [])

    def test_words_inside_a_tag_are_not_translated(self):
        old, new = (graph("V-1 > PSV-1 > FLARE", items={"PSV-1": {"tag": t}}) for t in ("PSV-1", "new 1"))
        self.assertTrue(any("new 1" in x for x in said(result(old, new), "vi")))

    def test_marks_show_what_the_finding_is_about(self):
        r = result(graph("V-1 > PSV-1 > FLARE", "V-1 > PSV-2 > FLARE"), graph("V-1 > PSV-1 > FLARE", "V-1 > HV-1! > PSV-2 > FLARE"))
        self.assertIn("PSV-2", r["relief"][0]["marks"]["new"])
        r = result(graph("V-1 > HV-1 > V-2"), graph("V-1 > V-2"))
        self.assertEqual(r["isolation"][0]["marks"]["new"], ["V-1", "V-2"])


class Large(unittest.TestCase):
    def test_nearest_ends_against_a_plain_walk(self):
        """Net works out all ends in one pass. Here each one is walked on its own."""
        net_module, rng = sys.modules["pid_rev.compare"], random.Random(5)
        roles = ("pass", "pass", "manual", "manual", "check", "equipment", "relief", "boundary")
        for _ in range(400):
            size = rng.randint(1, 14)
            nodes = {i: {"id": i, "tag": rng.choice((None, "T%d" % i)), "kind": "x", "role": rng.choice(roles), "closed": False, "ok": True} for i in range(size)}
            net = net_module.Net({"nodes": nodes, "edges": [{"a": rng.randrange(size), "b": rng.randrange(size), "service": None, "ok": True, "dir": True, "line": None} for _ in range(rng.randint(0, size * 2))]})

            def beyond(x, start):
                hit, seen, todo = set(), {start}, [x]
                while todo:
                    x = todo.pop()
                    if x in seen: continue
                    seen.add(x)
                    if nodes[x]["role"] in net_module.ENDS: hit.add(net.name(x))
                    else: todo += [y[0] for y in net.adj[x]]
                return tuple(sorted(hit))
            for i in nodes: self.assertEqual(net.ends(i), tuple(sorted(beyond(x[0], i) for x in net.adj[i])))

    def test_header_with_hundreds_of_valves(self):
        """Every valve sits between the same two headers. Minutes if each is walked again; the limit is generous for a slow machine."""
        runs = lambda first: ["V-1 > lineA", "lineB > V-2 > PSV-1 > FLARE"] + ["lineA > ~HV%d%s > lineB" % (i, first if i == 0 else "") for i in range(1200)]
        old, new = graph(*runs("")), graph(*runs("!"))
        t = time.perf_counter()
        r = result(old, new)
        self.assertLess(time.perf_counter() - t, 20)
        self.assertEqual([x["change"] for x in r["structure"]], ["untagged valve position"])


def dexpi(items, pipes, equipment="", segment="", root="<Model>"):
    """A small DEXPI 2.0.1 file: items as {id: (class, {property: text})}, pipes as [(from, to, {property: text})]"""
    data = lambda d: "".join('<Data property="%s"><String>%s</String></Data>' % kv for kv in d.items())
    obj = lambda i, c, d, more="": '<Object id="%s" type="Plant/X.%s">%s%s</Object>' % (i, c, data(d), more)
    part = lambda name, xs: '<Components property="%s">%s</Components>' % (name, xs)
    at = lambda end, i: '<References property="%s" objects="#%s"/>' % (end + ("Node" if i.startswith("node") else "Item"), i)
    vessel = obj("V1", "Vessel", {"TagName": "V-1"}, part("Nozzles", obj("N1", "ProcessNozzle", {}, part("Nodes", '<Object id="node1" type="Plant/X.PipingNode"/>'))) + part("Chambers", obj("C1", "Chamber", {})))
    segments = obj("S1", "PipingNetworkSegment", {}, segment + part("Items", "".join(obj(i, c, d) for i, (c, d) in items.items())) + part("Connections", "".join(obj("P%d" % k, "Pipe", d, at("Source", a) + at("Target", b)) for k, (a, b, d) in enumerate(pipes))))
    text = root + '<Object type="Plant/PlantModel" id="PM">' + part("TaggedPlantItems", vessel + equipment) + part("PipingNetworkSystems", obj("NS", "PipingNetworkSystem", {}, part("Segments", segments))) + "</Object></Model>"
    with tempfile.TemporaryDirectory() as folder:
        path = pathlib.Path(folder) / "x.xml"
        path.write_text(text, encoding="utf-8")
        return load(path)


class ShutIn(unittest.TestCase):
    def test_piping_added_to_a_section_with_the_same_valves(self):
        rest, services = ("T1 > PSV-1 > FLARE", "P-1 > CV-2 > P-2 > HV-2 > T2"), {"T1": "p", "T2": "p"}
        r = result(graph("P-1 > T1 > CV-1 > V-1", *rest, services=services), graph("P-1 > T1 > HV-1 > CV-1 > V-1", *rest, services=services))
        self.assertEqual([x["valves"] for x in r["trapped"]], [["HV-1", "CV-2", "HV-2"]])

    def trapped(self, old, new): return [(sorted(x["valves"]), x["one_way"], x["around"]) for x in result(old, new)["trapped"]]

    OLD = ("V-1 > P-1 > HV-1 > V-2",)

    def test_check_valve_before_a_pump(self):
        new = graph("V-1 > CV-1 > P-1 > HV-1 > V-2")
        self.assertEqual(self.trapped(graph(*self.OLD), new), [(["CV-1", "HV-1"], ["CV-1"], ["P-1"])])
        text = " ".join(x for _, rows in lines(result(graph(*self.OLD), new)) for _, x in rows)
        self.assertIn("can now be shut in by CV-1 (one way); HV-1, with no relief device on it (around P-1)", text)
        self.assertEqual(self.trapped(new, new), [])
        self.assertEqual(self.trapped(new, graph(*self.OLD)), [])

    def test_check_valve_the_other_way_lets_it_out(self):
        self.assertEqual(self.trapped(graph("V-1 > HV-1 > V-2"), graph("V-1 > HV-1 > CV-1 > V-2")), [])
        self.assertEqual(self.trapped(graph("V-1 > HV-1 > V-2"), graph("V-1 > CV-1 > HV-1 > V-2")), [(["CV-1", "HV-1"], ["CV-1"], [])])

    def test_a_relief_device_on_the_piping(self):
        safe = graph("V-1 > HV-1 > T1 > HV-2 > V-2", "T1 > PSV-1 > FLARE")
        self.assertEqual(self.trapped(graph("V-1 > HV-1 > T1 > V-2", "T1 > PSV-1 > FLARE"), safe), [])
        self.assertEqual(self.trapped(safe, graph("V-1 > HV-1 > T1 > HV-2 > V-2")), [(["HV-1", "HV-2"], [], [])])      # it was taken away
        self.assertEqual(self.trapped(graph("V-1 > HV-1 > V-2"), graph("V-1 > HV-1 > T1 > HV-2 > V-2", "PSV-1 > T1")), [(["HV-1", "HV-2"], [], [])])     # nothing leaves backwards through its outlet

    def test_a_relief_device_beyond_the_pump_does_not_count(self):
        self.assertEqual(self.trapped(graph("V-1 > P-1 > T1 > HV-1 > V-2", "T1 > PSV-1 > FLARE"), graph("V-1 > HV-2 > P-1 > T1 > HV-1 > V-2", "T1 > PSV-1 > FLARE")), [(["HV-1", "HV-2"], [], ["P-1"])])

    def test_the_other_side_of_an_exchanger(self):
        s = {"L1": "steam", "L2": "steam", "L3": "CW", "L4": "CW"}
        old = graph("V-1 > L1 > E-1 > L2 > PSV-1 > FLARE", "V-2 > L3 > E-1 > L4 > V-3", services=s)
        new = graph("V-1 > L1 > E-1 > HV-1 > L2 > PSV-1 > FLARE", "V-2 > L3 > HV-2 > E-1 > HV-3 > L4 > V-3", services=s)
        self.assertEqual(self.trapped(old, new), [(["HV-2", "HV-3"], [], ["E-1"])])

    def test_known_valves_around_something_else(self):
        self.assertEqual(self.trapped(graph("V-1 > HV-1 > HV-2 > V-2", "V-1 > P-1 > V-2"), graph("V-1 > HV-1 > P-1 > HV-2 > V-2")), [(["HV-1", "HV-2"], [], ["P-1"])])
        s = {"L1": "CW", "L2": "CW"}
        self.assertEqual(self.trapped(graph("V-1 > L1 > HV-1 > HV-2 > E-1 > L2 > V-2", services=s), graph("V-1 > L1 > HV-1 > E-1 > HV-3 > L2 > V-2", services=s)), [(["HV-1", "HV-3"], [], ["E-1"])])

    def test_open_ends_are_not_shut_in(self):
        self.assertEqual(self.trapped(graph("V-1 > HV-1 > V-2"), graph("V-1 > HV-1 > T1 > HV-2 > V-2", "T1 > FLARE")), [])
        self.assertEqual(self.trapped(graph("V-1 > HV-1 > V-2"), graph("V-1 > HV-1 > T1 > HV-2 > V-2", "T1 > T2")), [])

    def test_known_piping_is_not_said_again(self):
        old = graph("V-1 > HV-1 > T1 > HV-2 > V-2")
        self.assertEqual(self.trapped(old, graph("V-1 > HV-1 > T1 > T2 > HV-2 > V-2", "T2 > HV-3 > V-3")), [])
        self.assertEqual(self.trapped(old, graph("V-1 > HV-9 > T1 > HV-2 > V-2")), [])                             # only another number
        self.assertEqual(self.trapped(old, graph("V-1 > HV-1! > T1 > HV-2 > V-2")), [])

    def test_untagged_valves(self):
        self.assertEqual(len(self.trapped(graph("V-1 > V-2"), graph("V-1 > ~HV1 > ~HV2 > V-2"))), 1)
        same = graph("V-1 > ~HV1 > ~HV2 > V-2")
        self.assertEqual(self.trapped(same, same), [])

    def test_unconfirmed_relief_device(self):
        r = result(graph("V-1 > HV-1 > T1 > V-2"), graph("V-1 > HV-1 > T1 > HV-2 > V-2", "T1 > PSV-1 > FLARE", items={"PSV-1": {"confidence": 0.3}}))
        self.assertEqual((r["trapped"], [x for x in r["not_checked"] if x["why"] == "trapped_unsure"]), ([], [{"tag": "HV-1 + HV-2", "why": "trapped_unsure"}]))


PSV = {"PSV": ("SafetyValve", {"PositionNumber": "PSV-1"})}


class Dexpi(unittest.TestCase):
    def test_namespace_node_and_chamber(self):
        for root, start in (('<Model xmlns="http://example.org/dexpi">', "N1"), ("<Model>", "node1"), ("<Model>", "C1")):
            g = dexpi(PSV, [(start, "PSV", {})], root=root)
            self.assertEqual([(e["a"], e["b"], e["ok"]) for e in g["edges"]], [("V1", "PSV", True)])
            self.assertEqual(g["nodes"]["PSV"]["tag"], "PSV-1")

    def test_flow_direction_must_be_plain(self):
        for said_, sure in (("", True), ("SingleFlow", True), ("DualFlow", False), ("ReverseFlow", False), ("Unknown", False)):
            self.assertEqual([(e["ok"], e["dir"]) for e in dexpi(PSV, [("N1", "PSV", {"FlowDirection": said_})])["edges"]], [(sure, sure)], said_)

    def test_valve_positions(self):
        for prop, value, closed, ok, locked in (("NormallyOpen", "false", True, True, False), ("NormallyOpen", "true", False, True, False), ("IsNormallyClosed", "true", True, True, False), ("LockedOpen", "true", False, True, True),
                                                ("LockedOpen", "false", False, True, False), ("NormalPosition", "X.NormallyClosedPosition", True, True, False), ("NormalPosition", "half", False, False, False), ("FailAction", "FailClose", False, True, False)):
            n = dexpi({"HV": ("GateValve", {prop: value})}, [("N1", "HV", {})])["nodes"]["HV"]
            self.assertEqual((n["closed"], n["ok"], n["locked"]), (closed, ok, locked), prop + "=" + value)
        both = dexpi({"HV": ("GateValve", {"NormallyOpen": "true", "NormallyClosed": "true"})}, [("N1", "HV", {})])["nodes"]["HV"]
        self.assertFalse(both["ok"])
        blind = lambda c, d={}: (lambda n: (n["kind"], n["closed"], n["ok"]))(dexpi({"BL": (c, d)}, [("N1", "BL", {})])["nodes"]["BL"])
        self.assertEqual((blind("SpectacleBlind"), blind("SpectacleBlind", {"NormalPosition": "Closed"}), blind("BlindFlange")), (("spectacle_blind", False, False), ("spectacle_blind", True, True), ("blind", True, True)))

    def test_off_page_connectors_are_joined_only_when_clear(self):
        joined_ = lambda *classes: sum({e["a"], e["b"]} <= {"O0", "O1", "O2"} for e in dexpi({"O%d" % k: (c, {"PipeConnectorNumber": "7"}) for k, c in enumerate(classes)}, [("N1", "O0", {})])["edges"])
        into, out = "FlowInPipeOffPageConnector", "FlowOutPipeOffPageConnector"
        self.assertEqual((joined_(out, into), joined_(out, out), joined_(out, into, into)), (1, 0, 0))


if __name__ == "__main__": unittest.main()
