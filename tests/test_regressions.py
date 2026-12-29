# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Revision pairs covering relief and isolation findings."""
import unittest

from test_findings import PSV, compare, dexpi, graph, lines, relief, result


class RevisionPairs(unittest.TestCase):
    def test_parallel_headers(self):
        headers = {"V-2": {"kind": "flare_header"}, "V-3": {"kind": "header"}}
        open_run = "line > V-3 > FLARE"
        other = "V-1 > PSV-1 > line > V-2 > HV-1! > FLARE"
        old = graph(other, open_run, items=headers)
        new = graph(other, "line > V-3 > HV-2 > FLARE", items=headers)
        self.assertEqual([(x["old"], x["new"], x["valves"]) for x in result(old, new)["discharge"]],
                         [("open", "blockable", ["HV-2"])])

    def test_header_loop(self):
        headers = {"V-2": {"kind": "header"}, "V-3": {"kind": "header"}}
        loop = "V-1 > PSV-1 > V-2 > V-3 > V-2"
        old = graph(loop, "V-2 > FLARE", items=headers)
        new = graph(loop, items=headers)
        self.assertEqual([x["new"] for x in result(old, new)["discharge"]], ["none"])

    def test_xml_collectors(self):
        for kind in ("FlareHeader", "KnockoutDrum"):
            with self.subTest(kind=kind):
                equipment = ('<Object id="H" type="Plant/X.%s"><Data property="TagName">'
                             '<String>H-1</String></Data></Object><Object id="F" type="Plant/X.Flare"/>') % kind
                inlet = [("N1", "PSV", {}), ("PSV", "H", {})]
                old = dexpi(PSV, inlet + [("H", "F", {})], equipment)
                new = dexpi(dict(PSV, B=("LineBlind", {})), inlet + [("H", "B", {}), ("B", "F", {})], equipment)
                self.assertEqual([x["new"] for x in compare(old, new)["discharge"]], ["closed"])

    def test_blank_service(self):
        run = "V-1 > line1 > E-1 > line2 > PSV-1"
        old = graph(run, services={"line1": "oil", "line2": "oil"})
        new = graph(run, services={"line1": " ", "line2": " "})
        self.assertEqual(relief(result(old, new)).get(("V-1", "")), ("open", "none"))

    def test_first_connection(self):
        r = result(graph("V-1"), graph("V-1 > PSV-1"))
        self.assertEqual(relief(r), {("V-1", ""): ("none", "open")})

    def test_indirect_spare(self):
        runs = ("V-1 > PSV-1", "V-1 > V-2")
        r = result(graph(*runs, "V-2 > CV-1 > PSV-2"), graph(*runs, "PSV-2 > CV-1 > V-2"))
        self.assertIn(("V-1", "PSV-2", "none"),
                      [(x["tag"], o["device"], o["new"]) for x in r["relief"] for o in x["others"]])

    def test_uncertain_spare(self):
        runs = ("V-1 > PSV-1", "V-1 > HV-1 > PSV-2")
        r = result(graph(*runs), graph(runs[0], "V-1 > HV-1! > PSV-2", items={"HV-1": {"confidence": 0.3}}))
        self.assertFalse(r["relief"][0]["sure"])

    def test_duplicate_discharge(self):
        tags = {"PSV-2": {"tag": "PSV-1"}}
        old = graph("V-1 > PSV-1 > FLARE", "V-2 > PSV-2 > HV-1! > FLARE", items=tags)
        new = graph("V-1 > PSV-1 > HV-1! > FLARE", "V-2 > PSV-2 > FLARE", items=tags)
        self.assertEqual([(x["serves"], x["new"]) for x in result(old, new)["discharge"]],
                         [(["V-1"], "closed"), (["V-2"], "open")])

    def test_powered_replaces_blind(self):
        run = "V-1 > BL-1! > PSV-1"
        r = result(graph(run), graph(run, items={"BL-1": {"kind": "three_way_valve"}}))
        self.assertTrue(r["isolation"][0]["blind_lost"] and r["isolation"][0]["worse"])

    def test_urgent_first(self):
        old = graph("V-1 > HV-1! > PSV-1 > FLARE")
        new = graph("V-1 > HV-1 > PSV-1 > HV-2! > FLARE")
        self.assertEqual([urgent for urgent, _ in lines(result(old, new))[0][1]], [True, False])

    def test_uncertain_discharge_bypass(self):
        old = graph("V-1 > PSV-1 > FLARE")
        new = graph("V-1 > PSV-1 > HV-1! > FLARE", "PSV-1 > HV-2 > FLARE",
                    flows={("PSV-1", "HV-2"): {"confidence": 0.3}})
        self.assertEqual(result(old, new)["discharge"][0]["if_unconfirmed_is_wrong"], "closed")

    def test_discharge_restored(self):
        header = {"V-2": {"kind": "header"}}
        old = graph("V-1 > PSV-1 > V-2", items=header)
        new = graph("V-1 > PSV-1 > V-2 > FLARE", items=header)
        self.assertEqual([(x["old"], x["new"]) for x in result(old, new)["discharge"]], [("none", "open")])

    def test_long_header_chain(self):
        from pid_rev import Net, read_pidkg

        headers = ["V-%d" % i for i in range(1050)]
        g = graph(" > ".join(["PSV-1", *headers, "FLARE"]), items={i: {"kind": "header"} for i in headers})
        self.assertEqual(Net(read_pidkg(g)).discharge("PSV-1")["state"], "open")

    def test_untagged_powered_replaces_blind(self):
        r = result(graph("V-1 > ~BL! > PSV-1"), graph("V-1 > ~TV > PSV-1"))
        self.assertTrue(r["isolation"][0]["blind_lost"])
        self.assertIn("~TV", r["isolation"][0]["marks"]["new"])

    def test_uncertain_equipment(self):
        r = result(graph("V-1 > PSV-1"), graph("V-1 > HV-1! > PSV-1", items={"V-1": {"confidence": 0.2}}))
        self.assertFalse(r["relief"][0]["sure"] or r["isolation"][0]["sure"])
