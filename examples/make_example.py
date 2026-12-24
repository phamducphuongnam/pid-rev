# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Draw the example P&ID (two revisions) and write its graph from the same description. Plant, tags and numbers are invented.
Run: python examples/make_example.py          # writes rev_a.svg, rev_b.svg, rev_a.json, rev_b.json next to this file
The page.png files are the SVG files rendered at 3200 x 2000. The .xml files are pid-to-kg's DEXPI export of the .json files.

Revision B adds a ball valve on each process line of the two reboilers (closed at the standby one) and leaves out one check valve.
"""
import json
import pathlib

W, H = 1600, 1000
HERE = pathlib.Path(__file__).resolve().parent


class Sheet:
    def __init__(self, revision):
        self.revision, self.svg, self.nodes, self.edges = revision, [], [], []
        self.nodes.append({"id": "SHEET:PID-900", "type": "Sheet", "tag": None, "kind": None, "provenance": [], "attributes": {
            "page": 1, "drawing_number": "PID-900", "title": "Column with two reboilers", "revision": revision, "issue_status": "SIMULATED EXAMPLE, NOT A REAL PLANT"}})

    def node(self, i, type_, tag, kind, box, **attributes):
        x0, y0, x1, y1 = box
        self.nodes.append({"id": i, "type": type_, "tag": tag, "kind": kind, "confidence": 0.95, "attributes": attributes, "provenance": [
            {"sheet": "SHEET:PID-900", "page": 1, "bbox": [round(x0 / W, 4), round(y0 / H, 4), round(x1 / W, 4), round(y1 / H, 4)]}]})

    def draw(self, text): self.svg.append(text)

    def text(self, x, y, words, size=17, anchor="middle"):
        self.draw('<text x="%g" y="%g" font-size="%g" text-anchor="%s">%s</text>' % (x, y, size, anchor, words.replace("&", "&amp;").replace('"', "&quot;")))

    def equipment(self, i, kind, box):
        x0, y0, x1, y1 = box
        self.node(i, "Equipment", i, kind, box)
        self.draw('<rect x="%g" y="%g" width="%g" height="%g" rx="%g" class="item"/>' % (x0, y0, x1 - x0, y1 - y0, 40 if kind == "column" else 14))
        if kind == "column":
            for y in range(int(y0) + 70, int(y1) - 60, 45): self.draw('<path d="M%g %g H%g" class="thin"/>' % (x0, y, x1))
        else:
            for x in (x0 + 26, x1 - 26): self.draw('<path d="M%g %g V%g" class="thin"/>' % (x, y0, y1))
        self.draw('<rect x="%g" y="%g" width="96" height="38" fill="#fff"/>' % ((x0 + x1) / 2 - 48, (y0 + y1) / 2 - 19))
        self.text((x0 + x1) / 2, (y0 + y1) / 2 + 7, i, 20)

    def symbol(self, i, kind, x, y, tag=None, closed=False, right=True):
        """A valve centred on x, y of a horizontal run."""
        s = 1 if right else -1
        if kind == "relief_valve":
            self.node(i, "Component", tag, kind, (x - 22, y - 46, x + 26, y + 26))
            self.draw('<path d="M%g %g l22 -13 v26 z M%g %g l-13 22 h26 z" class="valve"/><path d="M%g %g v-12 l7 -4 l-14 -6 l14 -6 l-7 -5" class="thin"/>' % (x, y, x, y, x, y))
            self.text(x, y - 56, tag)
            return
        self.node(i, "Component", tag, kind, (x - 24, y - 16, x + 24, y + 16), **({"normal_position": "closed"} if closed else {}))
        self.draw('<rect x="%g" y="%g" width="40" height="6" fill="#fff"/>' % (x - 20, y - 3))
        if kind == "check_valve":
            self.draw('<path d="M%g %g v26 M%g %g v26 M%g %g l%g 26" class="line"/><path d="M%g %g l%g 0 l%g -9" class="thin"/>' % (x - 18, y - 13, x + 18, y - 13, x - 18 * s, y - 13, 36 * s, x + 18 * s, y + 13, -11 * s, 5 * s))
            return
        self.draw('<path d="M%g %g v26 L%g %g v26 z" class="valve%s"/>' % (x - 20, y - 13, x + 20, y - 13, " shut" if closed else ""))
        if kind == "ball_valve": self.draw('<circle cx="%g" cy="%g" r="8" class="valve%s"/>' % (x, y, " shut" if closed else ""))
        if closed: self.text(x, y + 36, "NC", 15)

    def boundary(self, i, words, x, y, right, direction):
        """An arrow-shaped connector whose pipe end is at x, y."""
        a, b = (x, x + 210) if right else (x - 210, x)
        if not any(n["id"] == i for n in self.nodes): self.node(i, "Boundary", None, None, (a, y - 20, b, y + 20), direction=direction)
        tip = right == (direction == "sink")
        p = "M%g %g H%g L%g %g L%g %g H%g z" % ((a, y - 20, b - 20, b, y, b - 20, y + 20, a) if tip else (b, y - 20, a + 20, a, y, a + 20, y + 20, b))
        self.draw('<path d="%s" class="item"/>' % p)
        self.text((a + b) / 2, y + 6, words, 15)

    def pipe(self, number, service, points, ends, inline=(), label=None):
        """Draw one line through points and join ends[0], the inline items and ends[1] with one pipe segment between each two."""
        self.svg.insert(0, '<path d="M%s" class="line"/>' % " L".join("%g %g" % p for p in points))
        (xa, ya), (xb, yb) = points[-2:]
        s = (xb > xa) - (xb < xa), (yb > ya) - (yb < ya)
        self.draw('<path d="M%g %g L%g %g L%g %g z" fill="#111"/>' % (xb, yb, xb - 16 * s[0] - 7 * s[1], yb - 16 * s[1] - 7 * s[0], xb - 16 * s[0] + 7 * s[1], yb - 16 * s[1] + 7 * s[0]))
        if label: self.text(label[0], label[1], number, 15)
        chain, short = [ends[0], *inline, ends[1]], number.split("-", 1)[1]
        for k, (a, b) in enumerate(zip(chain, chain[1:]), 1):
            i = "%s.%d" % (short, k)
            self.nodes.append({"id": i, "type": "PipeSegment", "tag": number, "kind": None, "confidence": 0.95, "attributes": {"line_id": short, "line_number": number, "service": service}, "provenance": []})
            for x, y in ((a, i), (i, b)):
                self.edges.append({"id": "E%03d" % (len(self.edges) + 1), "source": x, "target": y, "type": "FLOWS_TO", "confidence": 0.95, "sheet": "SHEET:PID-900",
                                   "attributes": {"flow_direction": "shown", "line_number": number}})

    def page(self):
        self.draw('<path d="M20 20 H1580 V980 H20 z M1080 860 H1580 M1080 860 V980 M1080 900 H1580 M1080 940 H1580 M1440 900 V980" class="thin"/>')
        for x, y, words, size in ((1095, 887, "COLUMN WITH TWO REBOILERS", 20), (1095, 927, "SIMULATED EXAMPLE, NOT A REAL PLANT", 16), (1455, 927, "REV  " + self.revision, 18),
                                  (1095, 967, "DRAWING  PID-900", 18), (1455, 967, "SHEET 1/1", 16)): self.text(x, y, words, size, "start")
        style = "text{font-family:Arial,Helvetica,sans-serif;fill:#111}.line{fill:none;stroke:#111;stroke-width:3}.thin{fill:none;stroke:#111;stroke-width:1.6}.item,.valve{fill:#fff;stroke:#111;stroke-width:2.4;stroke-linejoin:round}.valve.shut{fill:#111}"
        return '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d"><style>%s</style><rect width="100%%" height="100%%" fill="#fff"/>\n%s\n</svg>\n' % (W, H, W, H, style, "\n".join(self.svg))

    def graph(self):
        for n in self.nodes: n["label"] = n["tag"] or n["id"]
        return {"schema_version": "1.0", "generator": "examples/make_example.py", "generated_at": "2026-12-24T00:00:00Z", "plant": {"id": "example", "name": "Simulated example", "source_file": "none", "sheets": ["SHEET:PID-900"]},
                "nodes": self.nodes, "edges": self.edges, "issues": []}


def example(revision):
    s, new = Sheet(revision), revision == "B"
    s.equipment("C-101", "column", (740, 220, 860, 780))
    s.pipe('6"-P5', "process", [(800, 220), (800, 185), (1000, 185), (1000, 152)], ("C-101", "PSV-101"), label=(890, 175))
    s.symbol("PSV-101", "relief_valve", 1000, 130, "PSV-101")
    s.pipe('8"-F1', "flare", [(1022, 130), (1250, 130)], ("PSV-101", "FLARE"), label=(1130, 120))
    s.boundary("FLARE", "FLARE", 1250, 130, True, "sink")
    s.node("PT-101", "Instrument", "PT-101", "transmitter", (924, 274, 976, 326))
    s.draw('<path d="M860 300 H924" class="thin" stroke-dasharray="6 5"/><circle cx="950" cy="300" r="26" class="item"/>')
    s.text(950, 296, "PT", 15); s.text(950, 313, "101", 15)
    for name, right, x0 in (("A", False, 400), ("B", True, 1060)):
        e, near = "E-101" + name, 740 if not right else 860
        mid, valve = x0 + 70, 600 if not right else 1000
        s.equipment(e, "heat_exchanger", (x0, 545, x0 + 140, 675))
        n = 1 if not right else 3
        valves = [["V%d" % k] if new else [] for k in (n, n + 1)]
        s.pipe('6"-P%d' % n, "process", [(near, 740), (mid, 740), (mid, 675)], ("C-101", e), valves[0], (valve, 712))
        s.pipe('6"-P%d' % (n + 1), "process", [(mid, 545), (mid, 440), (near, 440)], (e, "C-101"), valves[1], (valve, 412))
        for k, y in ((n, 740), (n + 1, 440)):
            if new: s.symbol("V%d" % k, "ball_valve", valve, y, closed=right)
        side, end, hand = (x0 + 140, 1350, 1310) if right else (x0, 250, 290)
        check = [] if right or new else ["CV1"]
        for k, y, direction in ((n, 645, "source"), (n + 1, 575, "sink")):
            place = "HOT WATER " + ("SUPPLY" if direction == "source" else "RETURN")
            s.boundary(place, place, end, y, right, direction)
            points, ends = [(end, y), (side, y)], (place, e)
            if direction == "sink": points, ends = points[::-1], ends[::-1]
            s.pipe('4"-W%d' % k, "hot water", points, ends, ["HV%d" % k] + (check if direction == "source" else []), (hand, y + (38 if direction == "source" else -24)))
            s.symbol("HV%d" % k, "gate_valve", hand, y)
        if check: s.symbol("CV1", "check_valve", 350, 645)
    return s


if __name__ == "__main__":
    for r in "AB":
        s = example(r)
        (HERE / ("rev_%s.svg" % r.lower())).write_text(s.page(), encoding="utf-8")
        (HERE / ("rev_%s.json" % r.lower())).write_text(json.dumps(s.graph(), indent=1) + "\n", encoding="utf-8")
