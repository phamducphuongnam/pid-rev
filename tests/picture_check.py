# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Verify pid_rev.picture HTML output, mark placement, single image embedding, and edge cases.

Run: python tests/picture_check.py
"""
import copy
from html.parser import HTMLParser
import json
import pathlib
import re
import struct
import sys
import tempfile
import zlib

ROOT = pathlib.Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from pid_rev import compare, load
from pid_rev.picture import picture_html
from pid_rev.report import T

SHEET = ROOT / "examples"
VOID = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link", "meta", "param", "source", "track", "wbr"}


class Inspector(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack = []
        self.errors = []
        self.ids = []
        self.marks = []       # (article_id, side, node_id, num)
        self.images = []      # (id, href)
        self.sections = []
        self.has_title = False
        self.html_lang = None
        self.external_refs = []
        self._article = None

    def handle_starttag(self, tag, attrs):
        d = dict(attrs)
        if "id" in d:
            self.ids.append(d["id"])
        if tag == "html":
            self.html_lang = d.get("lang")
        if tag == "title":
            self.has_title = True
        if tag == "section" and "id" in d:
            self.sections.append(d["id"])
        if tag == "article":
            self._article = d.get("id")
        if tag == "g" and "data-node-id" in d:
            self.marks.append((self._article, d.get("data-side"), d.get("data-node-id"), d.get("data-mark-num")))
        if tag == "image":
            self.images.append((d.get("id"), d.get("href", "")))
        for k in ("src", "href"):
            v = d.get(k, "")
            if v.startswith(("http://", "https://", "//")):
                self.external_refs.append((tag, k, v))
        if tag not in VOID:
            self.stack.append(tag)

    def handle_startendtag(self, tag, attrs):
        d = dict(attrs)
        if "id" in d:
            self.ids.append(d["id"])
        if tag == "image":
            self.images.append((d.get("id"), d.get("href", "")))
        for k in ("src", "href"):
            v = d.get(k, "")
            if v.startswith(("http://", "https://", "//")):
                self.external_refs.append((tag, k, v))

    def handle_endtag(self, tag):
        if tag in VOID:
            return
        if tag == "article":
            self._article = None
        if not self.stack:
            self.errors.append(f"extra closing </{tag}>")
            return
        top = self.stack.pop()
        if top != tag:
            self.errors.append(f"mismatched </{tag}> (expected </{top}>)")


def parse_html(doc):
    p = Inspector()
    p.feed(doc)
    p.close()
    if p.stack:
        p.errors.append(f"unclosed tags: {p.stack}")
    return p


def valid_bbox_map(graph_path):
    raw = json.loads(pathlib.Path(graph_path).read_text(encoding="utf-8"))
    out = {}
    for n in raw.get("nodes") or ():
        ok = False
        for pr in n.get("provenance") or ():
            pg = pr.get("page")
            bb = pr.get("bbox")
            if isinstance(pg, int) and not isinstance(pg, bool) and pg >= 1 and isinstance(bb, list) and len(bb) == 4:
                if all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in bb) and 0 <= bb[0] <= bb[2] <= 1 and 0 <= bb[1] <= bb[3] <= 1:
                    ok = True
                    break
        out[n["id"]] = ok
    return out


def check_marks_and_images(doc, res, old_g, new_g, label):
    p = parse_html(doc)
    errs = []
    if p.errors:
        errs.append(f"{label}: HTML errors: {p.errors}")
    if len(p.ids) != len(set(p.ids)):
        dups = [x for x in set(p.ids) if p.ids.count(x) > 1]
        errs.append(f"{label}: duplicate ids: {dups}")
    if not p.has_title or not p.html_lang:
        errs.append(f"{label}: missing <title> or <html lang>")
    if p.external_refs:
        errs.append(f"{label}: external refs: {p.external_refs}")
    if p.sections[:3] != ["sec-relief", "sec-isolation", "sec-structure"]:
        errs.append(f"{label}: bad section order: {p.sections}")

    # Images embedded once per drawing page
    b64_hits = re.findall(r"data:image/png;base64,[A-Za-z0-9+/=]+", doc)
    if len(b64_hits) != len(p.images):
        errs.append(f"{label}: data URI count {len(b64_hits)} != <image> count {len(p.images)}")
    img_ids = [i for i, _ in p.images]
    if len(img_ids) != len(set(img_ids)):
        errs.append(f"{label}: duplicate <image> ids: {img_ids}")
    if len(set(b64_hits)) != len(b64_hits):
        errs.append(f"{label}: duplicate embedded PNG payload")

    # Every id in marks with a bbox appears in its finding; none without a bbox does
    has_bb = {"old": valid_bbox_map(old_g), "new": valid_bbox_map(new_g)}
    by_art = {}
    for art, side, nid, _ in p.marks:
        by_art.setdefault(art, set()).add((side, nid))
    n = 0
    for sec in ("relief", "isolation", "structure"):
        for item in res.get(sec) or []:
            n += 1
            art = f"f-{n}"
            got = by_art.get(art, set())
            want = set()
            for side in ("old", "new"):
                for nid in dict.fromkeys((item.get("marks") or {}).get(side) or []):
                    if has_bb[side].get(nid):
                        want.add((side, nid))
                    elif (side, nid) in got:
                        errs.append(f"{label}: {art} drew mark without bbox: {(side, nid)}")
            missing = want - got
            if missing:
                errs.append(f"{label}: {art} missing marks with bbox: {sorted(missing)}")
    return errs


def tiny_png(w=400, h=300, color=(255, 255, 255)):
    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data) & 0xFFFFFFFF)

    row = b"\x00" + bytes(color) * w
    ihdr = struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", ihdr) + chunk(b"IDAT", zlib.compress(row * h)) + chunk(b"IEND", b"")


def lum(hx):
    hx = hx.lstrip("#")
    vals = []
    for i in (0, 2, 4):
        c = int(hx[i : i + 2], 16) / 255.0
        vals.append(c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4)
    return 0.2126 * vals[0] + 0.7152 * vals[1] + 0.0722 * vals[2]


def contrast(fg, bg):
    a, b = sorted((lum(fg), lum(bg)))
    return (b + 0.05) / (a + 0.05)


def main():
    errs = []
    old_g = SHEET / "rev_a.json"
    new_g = SHEET / "rev_b.json"
    old_p = SHEET / "pages/rev_a"
    new_p = SHEET / "pages/rev_b"
    res = compare(load(old_g), load(new_g))

    doc = picture_html(res, old_g, new_g, old_p, new_p, lang="en")
    errs += check_marks_and_images(doc, res, old_g, new_g, "example-en")
    if T["en"]["note"] not in doc:
        errs.append("example-en: draft note missing")
    if doc.count("Marked positions are approximate") != 1:
        errs.append(f"example-en: expected approx note once, got {doc.count('Marked positions are approximate')}")
    # The example has 1 page each -> exactly 2 embedded images
    p = parse_html(doc)
    if len(p.images) != 2:
        errs.append(f"example-en: expected 2 images (1 per drawing), got {len(p.images)}")

    # Vietnamese check
    doc_vi = picture_html(res, old_g, new_g, old_p, new_p, lang="vi")
    errs += check_marks_and_images(doc_vi, res, old_g, new_g, "example-vi")
    if T["vi"]["note"] not in doc_vi:
        errs.append("example-vi: draft note missing")

    # Contrast checks for palette tokens used in picture.py
    for name, fg, bg, need in (
        ("body", "#111827", "#ffffff", 7.0),
        ("caption", "#374151", "#f8fafc", 4.5),
        ("pane-head", "#1e293b", "#f1f5f9", 4.5),
        ("note", "#111827", "#fff8e1", 7.0),
        ("approx", "#1e293b", "#f1f5f9", 7.0),
        ("link", "#0b4db8", "#ffffff", 4.5),
        ("badge-urgent", "#ffffff", "#b42318", 4.5),
        ("badge-primary", "#ffffff", "#0b4db8", 4.5),
        ("badge-secondary", "#ffffff", "#0f5c5c", 4.5),
    ):
        cr = contrast(fg, bg)
        if cr < need:
            errs.append(f"contrast {name} {fg}/{bg} = {cr:.2f} < {need}")

    # Synthetic edge cases: null bbox, invalid bbox, multi-page, empty result, size scaling
    with tempfile.TemporaryDirectory() as td:
        td = pathlib.Path(td)
        for s, c in (("old", (250, 250, 250)), ("new", (245, 245, 255))):
            for pg in (1, 2):
                d = td / s / "pages" / f"page_{pg:02d}"
                d.mkdir(parents=True)
                (d / "page.png").write_bytes(tiny_png(color=(c[0], c[1], max(0, c[2] - pg * 10))))
        g_old = {
            "nodes": [
                {"id": "EQ1", "type": "Equipment", "tag": "EQ1", "kind": "vessel", "provenance": [{"page": 1, "bbox": [0.2, 0.2, 0.4, 0.4]}]},
                {"id": "V_NULL", "type": "Component", "kind": "gate_valve", "provenance": [{"page": 1, "bbox": None}]},
                {"id": "V_BAD", "type": "Component", "kind": "gate_valve", "provenance": [{"page": 1, "bbox": [0.8, 0.2, 0.3, 0.5]}]},
                {"id": "V_P2", "type": "Component", "kind": "relief_valve", "tag": "PSV-2", "provenance": [{"page": 2, "bbox": [0.5, 0.5, 0.55, 0.58]}]},
            ]
        }
        g_new = copy.deepcopy(g_old)
        (td / "old.json").write_text(json.dumps(g_old))
        (td / "new.json").write_text(json.dumps(g_new))
        syn_res = {
            "relief": [
                {
                    "tag": "EQ1", "side": "", "worse": True, "old": "open", "new": "closed",
                    "old_device": "PSV-2", "new_device": "PSV-2", "valves": ["V_NULL"], "far": False, "sure": True,
                    "same_device": True, "others": [], "if_unconfirmed_is_wrong": None, "side_gone": False,
                    "marks": {"old": ["EQ1", "V_NULL", "V_BAD", "V_P2"], "new": ["EQ1", "V_NULL", "V_BAD", "V_P2"]},
                }
            ],
            "discharge": [], "new_items": [], "isolation": [],
            "structure": [
                {"change": "added", "tag": "V_NULL", "kind": "gate_valve", "marks": {"old": [], "new": ["V_NULL"]}},
            ],
            "not_checked": [],
            "warnings": {"old": [], "new": []},
        }
        sdoc = picture_html(syn_res, td / "old.json", td / "new.json", td / "old/pages", td / "new/pages", "en")
        errs += check_marks_and_images(sdoc, syn_res, td / "old.json", td / "new.json", "synthetic")
        if "position not recorded" not in sdoc:
            errs.append("synthetic: missing 'position not recorded' text")
        sp = parse_html(sdoc)
        if len(sp.images) != 4:
            errs.append(f"synthetic: expected 4 images (2 pages x 2 drawings), got {len(sp.images)}")

        # Empty result: 0 images embedded
        empty_res = {"relief": [], "discharge": [], "new_items": [], "isolation": [], "structure": [], "not_checked": [], "warnings": {"old": [], "new": []}}
        edoc = picture_html(empty_res, old_g, new_g, old_p, new_p, "en")
        errs += check_marks_and_images(edoc, empty_res, old_g, new_g, "empty")
        if parse_html(edoc).images:
            errs.append("empty: should not embed unused page images")

        # Scaling check: 60 extra findings should add well under 4 KB each
        base_doc = picture_html(res, old_g, new_g, old_p, new_p, "en")
        many = copy.deepcopy(res)
        many["structure"] = (many["structure"] * 21)[:63]
        many_doc = picture_html(many, old_g, new_g, old_p, new_p, "en")
        errs += check_marks_and_images(many_doc, many, old_g, new_g, "many-60")
        per_finding = (len(many_doc.encode("utf-8")) - len(base_doc.encode("utf-8"))) / (len(many["structure"]) - len(res["structure"]))
        if per_finding >= 4096:
            errs.append(f"many-60: grew by {per_finding:.0f} bytes/finding (>= 4096)")

    print(f"sample: {len(doc.encode('utf-8'))} bytes, {len(p.images)} images, {len(p.marks)} marks")
    print(f"scaling: {per_finding:.0f} bytes/finding (60 extra structure findings)")
    if errs:
        print(f"FAIL ({len(errs)})")
        for e in errs:
            print(" -", e)
        sys.exit(1)
    print("OK")


if __name__ == "__main__":
    main()
