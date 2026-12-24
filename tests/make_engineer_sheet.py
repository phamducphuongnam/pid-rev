# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Build a blind HTML test sheet for outside engineers: two drawings per case, no titles or answers.
Run: python tests/make_engineer_sheet.py <cases.json> <out.html> [case_id ...]
Score a returned answers file with: python tests/score_cases.py <answers.json>
"""
import collections
import html
import json
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
from tests.score_cases import EQ, build_graph
from pid_rev.compare import Net

COLORS = ["#0b57a4", "#b3261e", "#1b6e3c", "#7a3e9d", "#8a5a00", "#333333"]
HAND = {"gate_valve", "ball_valve", "globe_valve"}


def layout(r):
    """Layered layout along flow direction: ({id: (col, row)}, routed edge paths, edge list)."""
    ids = [i["id"] for i in r["items"]]
    edges = [(a, b, line["service"], n == 0) for line in r["lines"] for n, (a, b) in enumerate(zip(line["path"], line["path"][1:]))]
    out = collections.defaultdict(list)
    for a, b, _, _ in edges:
        out[a].append(b)
    color, back = {}, set()

    def visit(x):
        color[x] = 1
        for y in out[x]:
            if color.get(y) == 1: back.add((x, y))
            elif y not in color: visit(y)
        color[x] = 2

    incoming = {b for _, b, _, _ in edges}
    for x in sorted(ids, key=lambda x: x in incoming):
        if x not in color: visit(x)
    directed = [(b, a) if (a, b) in back else (a, b) for a, b, _, _ in edges]
    col = dict.fromkeys(ids, 0)
    for _ in ids:
        for a, b in directed:
            col[b] = max(col[b], col[a] + 1)
    for x in ids:  # pull sources next to what they feed
        targets = [col[b] for a, b in directed if a == x]
        if targets and not any(b == x for _, b in directed):
            col[x] = min(targets) - 1
    paths, layers, adj = [], collections.defaultdict(list), collections.defaultdict(list)
    for x in ids:
        layers[col[x]].append(x)
    for n, (a, b) in enumerate(directed):
        d = [a] + ["%d~%d" % (n, c) for c in range(col[a] + 1, col[b])] + [b]
        for c, x in enumerate(d[1:-1], col[a] + 1):
            layers[c].append(x)
        for x, y in zip(d, d[1:]):
            adj[x].append(y)
            adj[y].append(x)
        paths.append(d[::-1] if (edges[n][0], edges[n][1]) in back else d)
    y = {x: float(i) for v in layers.values() for i, x in enumerate(v)}
    for it in range(40):
        for c in sorted(layers, reverse=it % 2 == 1):
            want = {x: sum(y[k] for k in adj[x]) / len(adj[x]) if adj[x] else y[x] for x in layers[c]}
            layers[c].sort(key=want.get)
            prev = None
            for x in layers[c]:
                y[x] = want[x] if prev is None else max(want[x], prev + 1)
                prev = y[x]
            shift = sum(y[x] - want[x] for x in layers[c]) / len(layers[c])
            for x in layers[c]:
                y[x] -= shift
    col_of = {x: c for c, v in layers.items() for x in v}
    min_y = min(y.values())
    return {x: (col_of[x], y[x] - min_y) for x in y}, paths, edges


def svg(r):
    pos, paths, edges = layout(r)
    dx, dy = 158, 78
    pts_map = {x: (60 + c * dx, 40 + h * dy) for x, (c, h) in pos.items()}
    w = max(x for x, _ in pts_map.values()) + 60
    h = max(y for _, y in pts_map.values()) + 44
    items = {i["id"]: i for i in r["items"]}
    out, count, esc = [], 0, html.escape
    def half(x):
        if x not in items or items[x]["kind"] == "tee": return 0
        return 44 if items[x]["kind"] in EQ else 40 if items[x]["kind"] == "boundary" else 15
    services = sorted({line["service"] for line in r["lines"]})
    svc_color = lambda svc: COLORS[services.index(svc) % len(COLORS)]
    sides, slots = collections.defaultdict(set), collections.defaultdict(list)
    for a, b, svc, _ in edges:
        sides[a].add(svc)
        sides[b].add(svc)

    def offset(x, svc):
        if x not in items or items[x]["kind"] not in EQ or len(sides[x]) < 2:
            return 0
        return (sorted(sides[x]).index(svc) - (len(sides[x]) - 1) / 2) * 20 / (len(sides[x]) - 1)

    segs = []  # give each (node, service) pair its own vertical channel so different pipes never overlap
    for n, (d, (a, b, svc, _)) in enumerate(zip(paths, edges)):
        for m, x in zip(d, d[1:]):
            ya, yb = pts_map[m][1] + offset(m, svc), pts_map[x][1] + offset(x, svc)
            g = min(pos[m][0], pos[x][0])
            node_id = m if pos[m][0] < pos[x][0] else x
            k = (node_id if node_id in items else "~%d" % n, svc)
            if abs(ya - yb) > 0.5 and k not in slots[g]:
                slots[g].append(k)
            segs.append((n, ya, yb, g, k))
    for n, (d, (a, b, svc, _)) in enumerate(zip(paths, edges)):
        s = 1 if pts_map[d[-1]][0] >= pts_map[d[0]][0] else -1
        pts = [(pts_map[d[0]][0] + s * half(d[0]), pts_map[d[0]][1] + offset(d[0], svc))]
        for m, ya, yb, g, k in segs:
            if m != n: continue
            if abs(ya - yb) > 0.5:
                x = 60 + g * dx + 52 + (dx - 104) * (slots[g].index(k) + 1) / (len(slots[g]) + 1)
                pts += [(x, ya), (x, yb)]
        pts.append((pts_map[d[-1]][0] - s * half(d[-1]), pts_map[d[-1]][1] + offset(d[-1], svc)))
        out.append('<polyline points="%s" fill="none" stroke="%s" stroke-width="1.8"/>' % (" ".join("%.1f,%.1f" % p for p in pts), svc_color(svc)))
        x, y1 = pts[-1]
        out.append('<path d="M%.1f %.1fl%d -4v8z" fill="%s"/>' % (x - s * 1, y1, -s * 9, svc_color(svc)))
    w = max(w, 20 + 130 * len(services))
    h += 26
    for n, svc in enumerate(services):
        out.append(
            '<path d="M%d %.1fh24" stroke="%s" stroke-width="3"/><text x="%d" y="%.1f" font-size="11">%s</text>'
            % (16 + n * 130, h - 14, svc_color(svc), 46 + n * 130, h - 10, esc(svc.replace("_", " ")))
        )
    for i in r["items"]:
        x, y = pts_map[i["id"]]
        k = i["kind"]
        closed = i.get("normal_position") == "closed"
        label = i["tag"] or ""
        kind_text = k.replace("_", " ")
        if k in HAND and not i["tag"]:
            count += 1
            label = "#%d" % count
        fill = "#222" if closed else "#fff"
        bowtie = '<path d="M%.1f %.1fv16l28 -16v16z" fill="%s" stroke="#222" stroke-width="1.4"/>' % (x - 14, y - 8, fill)
        text = lambda t, offset_y, sz=11, extra="": (
            '<text x="%.1f" y="%.1f" font-size="%s" text-anchor="middle" %s>%s</text>' % (x, y + offset_y, sz, extra, esc(t))
        )
        if k == "tee":
            out.append('<circle cx="%.1f" cy="%.1f" r="3.5" fill="#333"/>' % (x, y))
        elif k in EQ:
            rx = 18 if k in ("centrifugal_pump", "compressor") else 3
            out += [
                '<rect x="%.1f" y="%.1f" width="88" height="36" rx="%d" fill="#e8f0fa" stroke="#222"/>' % (x - 44, y - 18, rx),
                text(label, -2, 12, 'font-weight="600"'),
                text(kind_text, 11, 9.5),
            ]
        elif k == "boundary":
            out += [
                '<rect x="%.1f" y="%.1f" width="80" height="22" fill="#f4f4f4" stroke="#666" stroke-dasharray="4 3"/>' % (x - 40, y - 11),
                text(label, 4, 9 if len(label) > 11 else 10.5),
            ]
        elif k in ("relief_valve", "rupture_disc"):
            out += [
                '<path d="M%.1f %.1fl-14 26h28z" fill="#ffe0a8" stroke="#222"/>' % (x, y - 14),
                text(label, 25, 11, 'font-weight="600"'),
                text(kind_text, 35, 9),
            ]
        elif k == "check_valve":  # arrow points in the allowed flow direction
            t = next((pts_map[d[1]][0] for d in paths if d[0] == i["id"]), x + 1)
            s = 1 if t >= x else -1
            rot = "" if s > 0 else "rotate(180 %.1f %.1f)" % (x, y)
            out += [
                '<rect x="%.1f" y="%.1f" width="28" height="16" fill="#fff" stroke="#222"/>'
                '<path d="M%.1f %.1fh16m-6 -5l6 5l-6 5" transform="%s" fill="none" stroke="#222" stroke-width="2"/>'
                % (x - 14, y - 8, x - 8, y, rot),
                text("check", 20, 9.5),
            ]
        else:
            out += [bowtie, text(label, -13, 11, 'font-weight="600"'), text(kind_text, 19, 9.5)]
            if closed:
                out.append(text("CLOSED", 29, 9.5, 'font-weight="700"'))
    return (
        '<svg xmlns="http://www.w3.org/2000/svg" width="%d" height="%d" viewBox="0 0 %d %d"'
        ' font-family="Helvetica,Arial,sans-serif" fill="#1c232b" role="img">%s</svg>' % (w, h, w, h, "".join(out))
    )


def render_page(data):
    cases, body = [], []
    for idx, c in enumerate(data, 1):
        a, b = Net(build_graph(c["old"])), Net(build_graph(c["new"]))
        va, vb = svg(c["old"]), svg(c["new"])
        targets = [
            (t, s)
            for t in sorted(set(a.tag) & set(b.tag))
            if a.n[a.tag[t]]["role"] == "equipment"
            for s in sorted(set(a.sides(a.tag[t])) & set(b.sides(b.tag[t])))
        ]
        cases.append({"id": "K%02d" % idx, "old": c["old"], "new": c["new"], "muc": targets})
        select = lambda name: (
            '<select name="%s"><option value="">Choose</option>%s</select>'
            % (name, "".join('<option>%s</option>' % x for x in ("open", "blockable", "closed", "none")))
        )
        rows = "".join(
            '<tr><th>%s%s</th><td>%s</td><td>%s</td></tr>'
            % (html.escape(t), " (%s side)" % html.escape(s) if s else "", select("%d|%d|old" % (idx - 1, k)), select("%d|%d|new" % (idx - 1, k)))
            for k, (t, s) in enumerate(targets)
        )
        equip = sorted({t for t, _ in targets})
        valve_rows = "".join(
            '<tr><th>%s</th><td><input type="number" min="0" name="%d|%s|add" aria-label="added"></td>'
            '<td><input type="number" min="0" name="%d|%s|rem" aria-label="removed"></td></tr>'
            % (html.escape(t), idx - 1, html.escape(t), idx - 1, html.escape(t))
            for t in equip
        )
        body.append(
            '<section><h2>Case %d of %d</h2><h3>Old revision</h3><div class="v">%s</div><h3>New revision</h3><div class="v">%s</div>'
            '<table><tr><th>Best path to a relief device inlet</th><td>Old</td><td>New</td></tr>%s</table>'
            '<table><tr><th>First hand valves around the item</th><td>Entered the list</td><td>Left the list</td></tr>%s</table>'
            '<label>Comment, or why the question is unfair<textarea name="%d|note"></textarea></label></section>'
            % (idx, len(data), va, vb, rows, valve_rows, idx - 1)
        )
    return TEMPLATE.replace("@BODY@", "".join(body)).replace("@CASES@", json.dumps(cases).replace("</", "<\\/"))


TEMPLATE = (
    '<!DOCTYPE html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
    '<title>P&amp;ID revision test for engineers</title><style>\n'
    ':root{color-scheme:light}body{background:#fff;color:#1c232b;font:16px/1.5 system-ui,sans-serif;max-width:1100px;margin:0 auto;padding:24px}'
    'section{border-top:2px solid #8a94a0;margin-top:36px;padding-top:12px}\n'
    '.v svg{max-width:100%;height:auto}.v{border:1px solid #a9b2bc;padding:8px}'
    'table{border-collapse:collapse;margin:16px 0}th,td{border:1px solid #a9b2bc;padding:6px 12px;text-align:left}'
    'select,input{font:inherit;padding:4px}input{width:80px}\n'
    'textarea{display:block;width:100%;font:inherit}'
    'button{font:inherit;font-weight:600;padding:10px 20px;background:#0b57a4;color:#fff;border:0;border-radius:6px}'
    '.thieu{outline:3px solid #b3261e}</style>\n'
    '<h1>P&amp;ID revision test for engineers</h1>'
    '<p>All drawings are simulated. Work from the drawing alone and do not use a tool. '
    'Your answers stay on this computer until you send the file.</p>\n'
    '<p><b>Path state</b>, judged on the best path from the item to the inlet of a relief valve or rupture disc:</p>'
    '<ul><li><b>open</b>: no valve on the path can be shut</li>'
    '<li><b>blockable</b>: the path has a valve that can be shut, none is drawn closed</li>'
    '<li><b>closed</b>: at least one valve on the path is drawn closed</li>'
    '<li><b>none</b>: there is no path</li></ul>\n'
    '<p>Best path means the fewest closed valves, then the fewest valves that can be shut. '
    'Control, on/off and hand valves can all be shut. Pressure travels both ways in pipe, one way through a check valve, '
    'through vessels and columns, not through pumps or compressors, and through an exchanger or filter only between lines of the same service.</p>\n'
    '<p><b>First hand valves</b>: follow every branch from the item to the first hand valve. '
    'Pass through control, on/off and check valves; stop at other equipment, boundaries and relief devices. '
    'Untagged hand valves are numbered separately in each drawing, so #1 may be a different valve in the other revision. '
    'Leave a count empty for zero. Black symbols are drawn closed. Line colour shows the service; '
    'lines are joined only at a dot or at a symbol, and crossing lines are not connected.</p>\n'
    '<form id="f">@BODY@<section><label>Your role and years of experience (no name needed)<textarea name="who"></textarea></label>'
    '<p><button>Save answers to a file</button> <span id="t" role="status"></span></p></section></form>\n'
    '<script>const C=@CASES@,f=document.getElementById(\'f\');f.onsubmit=e=>{e.preventDefault();'
    'const v=n=>f.elements[n].value;let m=0;f.querySelectorAll(\'select\').forEach(s=>{const x=!s.value;'
    's.classList.toggle(\'thieu\',x);m+=x});\n'
    'if(m){document.getElementById(\'t\').textContent=m+\' path states still to choose (outlined in red)\';'
    'f.querySelector(\'.thieu\').focus();return}\n'
    'const r=C.map((c,i)=>{const a={},d={};new Set(c.muc.map(x=>x[0])).forEach(t=>{'
    'if(+v(i+\'|\'+t+\'|add\'))a[t]=+v(i+\'|\'+t+\'|add\');if(+v(i+\'|\'+t+\'|rem\'))d[t]=+v(i+\'|\'+t+\'|rem\')});\n'
    'return{id:c.id,title:\'\',old:c.old,new:c.new,'
    'expect:c.muc.map((x,k)=>({tag:x[0],side:x[1],old:v(i+\'|\'+k+\'|old\'),new:v(i+\'|\'+k+\'|new\')})),'
    'isolation_added:a,isolation_removed:d,why:v(i+\'|note\')}});r[0].who=v(\'who\');\n'
    'const l=document.createElement(\'a\');l.href=URL.createObjectURL(new Blob([JSON.stringify(r)],{type:\'application/json\'}));'
    'l.download=\'answers.json\';l.click();document.getElementById(\'t\').textContent=\'Saved as answers.json\'}</script></html>'
)


if __name__ == "__main__":
    data = json.loads(pathlib.Path(sys.argv[1]).read_text())
    if len(sys.argv) > 3:
        data = [c for c in data if c["id"] in sys.argv[3:]]
    pathlib.Path(sys.argv[2]).write_text(render_page(data))
    print(len(data), "cases,", sys.argv[2])
