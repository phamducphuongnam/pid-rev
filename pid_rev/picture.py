# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Self-contained HTML view showing each P&ID revision finding cropped side by side on the drawings."""
import base64
from html import escape
import json
import math
import pathlib
import struct

from .report import T, drawings, notes, row

UI = {
    "en": {
        "old": "Old revision",
        "new": "New revision",
        "page": "p.",
        "enlarge": "Enlarge",
        "enlarge_hint": "Click drawing or press Enter to enlarge",
        "close": "Close",
        "full": "Show full sheet",
        "cropped": "Show cropped area",
        "missing_bbox": "position not recorded",
        "missing_img": "drawing image not available",
        "not_in_rev": "not in this revision",
        "same_area": "not in this revision (same sheet area shown)",
        "approx": "Marked positions are approximate: check the symbol on the drawing.",
        "legend_primary": "item itself",
        "legend_urgent": "item itself (urgent)",
        "legend_related": "related valve / device",
        "jump": "Sections",
        "summary": "{r} relief · {i} isolation · {s} drawing changes",
    },
    "vi": {
        "old": "Bản cũ",
        "new": "Bản mới",
        "page": "tr.",
        "enlarge": "Phóng to",
        "enlarge_hint": "Bấm vào bản vẽ hoặc nhấn Enter để phóng to",
        "close": "Đóng",
        "full": "Xem toàn trang",
        "cropped": "Xem vùng cắt",
        "missing_bbox": "chưa ghi vị trí",
        "missing_img": "không tìm thấy ảnh trang bản vẽ",
        "not_in_rev": "không có ở bản này",
        "same_area": "không có ở bản này (hiện cùng vùng bản vẽ)",
        "approx": "Vị trí khoanh chỉ gần đúng: hãy kiểm lại ký hiệu trên bản vẽ.",
        "legend_primary": "hạng mục chính",
        "legend_urgent": "hạng mục chính (ưu tiên)",
        "legend_related": "van / thiết bị liên quan",
        "jump": "Mục lục",
        "summary": "{r} đường xả · {i} cô lập · {s} thay đổi bản vẽ",
    },
}


def _png_size(path):
    with open(path, "rb") as f:
        head = f.read(24)
    if len(head) < 24 or head[:8] != b"\x89PNG\r\n\x1a\n" or head[12:16] != b"IHDR":
        raise ValueError(f"{path}: not a valid PNG")
    w, h = struct.unpack(">II", head[16:24])
    if w <= 0 or h <= 0:
        raise ValueError(f"{path}: invalid PNG dimensions")
    return w, h


def _valid_bbox(bb):
    if not isinstance(bb, (list, tuple)) or len(bb) != 4:
        return None
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v) for v in bb):
        return None
    x0, y0, x1, y1 = (float(v) for v in bb)
    if not (0.0 <= x0 <= x1 <= 1.0 and 0.0 <= y0 <= y1 <= 1.0):
        return None
    return (x0, y0, x1, y1)


def _page_file(pages_dir, page):
    root = pathlib.Path(pages_dir)
    for name in (f"page_{page:02d}", f"page_{page}"):
        p = root / name / "page.png"
        if p.is_file():
            return p
    return None


def _node_index(graph_path, pages_dir):
    raw = json.loads(pathlib.Path(graph_path).read_text(encoding="utf-8"))
    out = {}
    for n in raw.get("nodes") or ():
        nid = n.get("id")
        if not nid:
            continue
        loc = None
        for pr in n.get("provenance") or ():
            pg = pr.get("page")
            if isinstance(pg, bool) or not isinstance(pg, int) or pg < 1:
                continue
            bb = _valid_bbox(pr.get("bbox"))
            if bb is not None:
                loc = (pg, bb) if _page_file(pages_dir, pg) is not None else (pg, bb, False)
                break
        out[nid] = {
            "id": nid,
            "tag": n.get("tag"),
            "kind": n.get("kind") or n.get("type") or "",
            "loc": loc,
        }
    return out


def _node_label(idx, nid):
    info = idx.get(nid)
    if not info:
        return nid
    kind = info["kind"].replace("_", " ").strip()
    if info["tag"]:
        return f"{info['tag']} ({kind})" if kind else info["tag"]
    return f"{kind} without a tag" if kind else nid


def _pair_numbers(old_ids, new_ids, old_idx, new_idx):
    def match_key(idx, nid):
        info = idx.get(nid)
        return (info["tag"] if info and info["tag"] else nid)

    nums = {"old": {}, "new": {}}
    by_key = {}
    nxt = 1
    if old_ids:
        nums["old"][old_ids[0]] = nxt
        by_key[match_key(old_idx, old_ids[0])] = nxt
        nxt += 1
    if new_ids:
        nk0 = match_key(new_idx, new_ids[0])
        if old_ids and nk0 in by_key:
            nums["new"][new_ids[0]] = by_key[nk0]
        elif old_ids:
            nums["new"][new_ids[0]] = 1
        else:
            nums["new"][new_ids[0]] = nxt
            by_key[nk0] = nxt
            nxt += 1
    for nid in old_ids[1:]:
        k = match_key(old_idx, nid)
        if k not in by_key:
            by_key[k] = nxt
            nxt += 1
        nums["old"][nid] = by_key[k]
    for nid in new_ids[1:]:
        k = match_key(new_idx, nid)
        if k not in by_key:
            by_key[k] = nxt
            nxt += 1
        nums["new"][nid] = by_key[k]
    return nums


def _norm_window(boxes):
    x0 = min(b[0] for b in boxes)
    y0 = min(b[1] for b in boxes)
    x1 = max(b[2] for b in boxes)
    y1 = max(b[3] for b in boxes)
    bw, bh = x1 - x0, y1 - y0
    pad_x = max(0.045, bw * 0.35)
    pad_y = max(0.055, bh * 0.45)
    w = max(0.22, bw + 2 * pad_x)
    h = max(0.20, bh + 2 * pad_y)
    # Keep crop aspect readable on both narrow and wide viewports
    if w / h > 2.2:
        h = w / 2.2
    elif w / h < 1.05:
        w = h * 1.05
    w, h = min(1.0, w), min(1.0, h)
    cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
    vx = min(max(0.0, cx - w / 2.0), 1.0 - w)
    vy = min(max(0.0, cy - h / 2.0), 1.0 - h)
    return (vx, vy, w, h)


def _pixel_vb(nw, img_w, img_h):
    vx, vy, vw, vh = nw
    return (round(vx * img_w, 1), round(vy * img_h, 1), round(vw * img_w, 1), round(vh * img_h, 1))


def _place_badge(bx, by, rx, ry, br, vb, placed, avoid):
    vx, vy, vw, vh = vb
    margin = br * 1.15
    candidates = [
        (bx + rx + br * 0.55, by - ry - br * 0.45),
        (bx + rx + br * 0.55, by + ry + br * 0.45),
        (bx - rx - br * 0.55, by - ry - br * 0.45),
        (bx - rx - br * 0.55, by + ry + br * 0.45),
        (bx + rx + br * 1.05, by),
        (bx - rx - br * 1.05, by),
        (bx, by - ry - br * 1.05),
        (bx, by + ry + br * 1.05),
    ]
    lo_x, hi_x = vx + margin, vx + vw - margin
    lo_y, hi_y = vy + margin, vy + vh - margin
    best = None
    for cx, cy in candidates:
        cx = min(max(cx, lo_x), hi_x)
        cy = min(max(cy, lo_y), hi_y)
        if any(math.hypot(cx - px, cy - py) < br * 2.15 for px, py in placed):
            continue
        if any(abs(cx - ax) < arx + br * 1.1 and abs(cy - ay) < ary + br * 1.1 for ax, ay, arx, ary in avoid):
            if best is None:
                best = (cx, cy)
            continue
        return cx, cy
    if best is not None:
        return best
    for k in range(1, 10):
        for ang in (0.0, 0.785, -0.785, 1.57, -1.57, 2.356, -2.356, 3.1416):
            cx = min(max(bx + math.cos(ang) * (rx + br * (1.2 + k * 0.9)), lo_x), hi_x)
            cy = min(max(by + math.sin(ang) * (ry + br * (1.2 + k * 0.9)), lo_y), hi_y)
            if not any(math.hypot(cx - px, cy - py) < br * 2.15 for px, py in placed):
                return cx, cy
    return min(max(bx + rx + br * 0.55, lo_x), hi_x), min(max(by - ry - br * 0.55, lo_y), hi_y)


def _page_bboxes(idx, page):
    return [info["loc"][1] for info in idx.values() if info["loc"] is not None and info["loc"][0] == page]


def _mark_svg(ref_id, side, vb, marks, img_w, img_h, aria_label, urgent, other_boxes=()):
    vx, vy, vw, vh = vb
    s = vw
    sw = max(2.0, s * 0.0058)
    sw_bg = sw * 2.0
    pad = max(10.0, s * 0.009)
    min_r = s * 0.019
    br = s * 0.026
    fs = s * 0.032
    placed = []
    avoid = []
    for bb in other_boxes:
        bx0, by0, bx1, by1 = bb[0] * img_w, bb[1] * img_h, bb[2] * img_w, bb[3] * img_h
        avoid.append(((bx0 + bx1) / 2.0, (by0 + by1) / 2.0, (bx1 - bx0) / 2.0, (by1 - by0) / 2.0))
    shapes_meta = []
    for m in marks:
        x0, y0, x1, y1 = m["bbox"][0] * img_w, m["bbox"][1] * img_h, m["bbox"][2] * img_w, m["bbox"][3] * img_h
        bw, bh = x1 - x0, y1 - y0
        cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0
        is_rect = bw > s * 0.11 or bh > s * 0.11
        rx = bw / 2.0 + pad if is_rect else max(bw / 2.0 + pad, min_r)
        ry = bh / 2.0 + pad if is_rect else max(bh / 2.0 + pad, min_r)
        shapes_meta.append((m, cx, cy, rx, ry, is_rect))
        avoid.append((cx, cy, rx * 0.9, ry * 0.9))
    parts = [
        f'<svg class="dwg" viewBox="{vx} {vy} {vw} {vh}" '
        f'data-crop-vb="{vx} {vy} {vw} {vh}" data-full-vb="0 0 {img_w} {img_h}" '
        f'role="img" aria-label="{escape(aria_label)}">'
        f'<use href="#{ref_id}"/>'
    ]
    for m, cx, cy, rx, ry, is_rect in shapes_meta:
        primary = m["primary"]
        color = "#b42318" if (primary and urgent) else ("#0b4db8" if primary else "#0f5c5c")
        dash = "" if primary else f' stroke-dasharray="{s * 0.019:.1f} {s * 0.011:.1f}"'
        tx, ty = _place_badge(cx, cy, rx, ry, br, vb, placed, avoid)
        placed.append((tx, ty))
        attrs = (
            f'class="mk" data-side="{side}" data-node-id="{escape(m["id"])}" '
            f'data-mark-num="{m["num"]}" data-primary="{1 if primary else 0}" '
            f'data-urgent="{1 if (primary and urgent) else 0}" '
            f'data-cx="{cx:.1f}" data-cy="{cy:.1f}" data-rx="{rx:.1f}" data-ry="{ry:.1f}" '
            f'data-rect="{1 if is_rect else 0}"'
        )
        if is_rect:
            corner = max(6.0, s * 0.012)
            bg = (
                f'<rect class="mk-bg" x="{cx - rx:.1f}" y="{cy - ry:.1f}" width="{2 * rx:.1f}" height="{2 * ry:.1f}" '
                f'rx="{corner:.1f}" fill="none" stroke="#fff" stroke-opacity=".92" stroke-width="{sw_bg:.1f}"/>'
            )
            fg = (
                f'<rect class="mk-fg" x="{cx - rx:.1f}" y="{cy - ry:.1f}" width="{2 * rx:.1f}" height="{2 * ry:.1f}" '
                f'rx="{corner:.1f}" fill="none" stroke="{color}" stroke-width="{sw:.1f}"{dash}/>'
            )
        else:
            bg = (
                f'<ellipse class="mk-bg" cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" '
                f'fill="none" stroke="#fff" stroke-opacity=".92" stroke-width="{sw_bg:.1f}"/>'
            )
            fg = (
                f'<ellipse class="mk-fg" cx="{cx:.1f}" cy="{cy:.1f}" rx="{rx:.1f}" ry="{ry:.1f}" '
                f'fill="none" stroke="{color}" stroke-width="{sw:.1f}"{dash}/>'
            )
        if primary:
            badge = (
                f'<circle class="mk-b" cx="{tx:.1f}" cy="{ty:.1f}" r="{br:.1f}" fill="{color}" '
                f'stroke="#fff" stroke-width="{sw * 0.75:.1f}"/>'
                f'<text class="mk-t" x="{tx:.1f}" y="{ty + fs * 0.35:.1f}" font-size="{fs:.1f}" '
                f'font-weight="700" font-family="system-ui,sans-serif" text-anchor="middle" fill="#fff">{m["num"]}</text>'
            )
        else:
            badge = (
                f'<rect class="mk-b" x="{tx - br:.1f}" y="{ty - br:.1f}" width="{2 * br:.1f}" height="{2 * br:.1f}" '
                f'rx="{br * 0.38:.1f}" fill="{color}" stroke="#fff" stroke-width="{sw * 0.75:.1f}"/>'
                f'<text class="mk-t" x="{tx:.1f}" y="{ty + fs * 0.35:.1f}" font-size="{fs:.1f}" '
                f'font-weight="700" font-family="system-ui,sans-serif" text-anchor="middle" fill="#fff">{m["num"]}</text>'
            )
        parts.append(f"<g {attrs}>{bg}{fg}{badge}</g>")
    parts.append("</svg>")
    return "".join(parts)


def _embed_image(pool, side, page, pages_dir):
    key = (side, page)
    if key in pool:
        return pool[key]
    p = _page_file(pages_dir, page)
    if p is None:
        return None
    w, h = _png_size(p)
    b64 = base64.b64encode(p.read_bytes()).decode("ascii")
    entry = {"id": f"pg-{side}-{page}", "w": w, "h": h, "b64": b64}
    pool[key] = entry
    return entry


def _dedupe(seq):
    return list(dict.fromkeys(seq or ()))


def picture_html(result, old_path, new_path, old_pages, new_pages, lang="en"):
    t = T[lang]
    ui = UI[lang]
    idxs = {"old": _node_index(old_path, old_pages), "new": _node_index(new_path, new_pages)}
    pages_dirs = {"old": old_pages, "new": new_pages}
    pool = {}

    sections = [(("relief", "discharge", "new_items", "trapped"), "sec-relief", t["relief"]), (("isolation",), "sec-isolation", t["iso"]), (("structure",), "sec-structure", t["str"])]
    findings = {sec_id: [(key, x) for key in keys for x in result.get(key, ())] for keys, sec_id, _ in sections}
    body_parts = []
    nav_links = []
    finding_n = 0

    for _, sec_id, heading in sections:
        items = [(item, row(key, item, lang)) for key, item in findings[sec_id]]
        items.sort(key=lambda pair: not pair[1][0])
        nav_links.append(f'<a href="#{sec_id}">{escape(heading)} ({len(items)})</a>')
        cards = []
        for item, (urgent, text) in items:
            finding_n += 1
            marks_in = item.get("marks") or {}
            ids_by = {"old": _dedupe(marks_in.get("old")), "new": _dedupe(marks_in.get("new"))}
            nums = _pair_numbers(ids_by["old"], ids_by["new"], idxs["old"], idxs["new"])

            located = {"old": {}, "new": {}}
            unlocated = {"old": [], "new": []}
            missing_img = {"old": [], "new": []}
            for side in ("old", "new"):
                for pos, nid in enumerate(ids_by[side]):
                    info = idxs[side].get(nid)
                    loc = info["loc"] if info else None
                    if loc is None:
                        unlocated[side].append(nid)
                        continue
                    pg, bb = loc[0], loc[1]
                    if len(loc) == 3:
                        missing_img[side].append((nid, pg))
                        continue
                    located[side].setdefault(pg, []).append({
                        "id": nid,
                        "num": nums[side][nid],
                        "primary": pos == 0,
                        "bbox": bb,
                        "label": _node_label(idxs[side], nid),
                    })

            panes = []
            for side in ("old", "new"):
                side_name = ui[side]
                if not ids_by[side]:
                    # Item absent on this revision: show same sheet area without any mark when available
                    ref_pages = sorted(located["new" if side == "old" else "old"])
                    if ref_pages:
                        pg = ref_pages[0]
                        other_boxes = [m["bbox"] for m in located["new" if side == "old" else "old"][pg]]
                        emb = _embed_image(pool, side, pg, pages_dirs[side])
                        if emb is not None:
                            vb = _pixel_vb(_norm_window(other_boxes), emb["w"], emb["h"])
                            cap = f"{side_name} · {ui['page']}{pg} — {ui['same_area']}"
                            svg = _mark_svg(emb["id"], side, vb, [], emb["w"], emb["h"], cap, False)
                            panes.append(f'<span class="pane"><span class="ph">{escape(cap)}</span>{svg}</span>')
                            continue
                    panes.append(
                        f'<span class="pane"><span class="ph">{escape(side_name)}</span>'
                        f'<span class="blank">{escape(ui["not_in_rev"])}</span></span>'
                    )
                    continue
                if not located[side]:
                    why = ui["missing_img"] if missing_img[side] and not unlocated[side] else ui["missing_bbox"]
                    panes.append(
                        f'<span class="pane"><span class="ph">{escape(side_name)}</span>'
                        f'<span class="blank">{escape(why)}</span></span>'
                    )
                    continue
                for pg in sorted(located[side]):
                    emb = _embed_image(pool, side, pg, pages_dirs[side])
                    if emb is None:
                        panes.append(
                            f'<span class="pane"><span class="ph">{escape(side_name)} · {ui["page"]}{pg}</span>'
                            f'<span class="blank">{escape(ui["missing_img"])}</span></span>'
                        )
                        continue
                    shared = located["old"].get(pg, []) + located["new"].get(pg, [])
                    vb = _pixel_vb(_norm_window([m["bbox"] for m in shared]), emb["w"], emb["h"])
                    cap = f"{side_name} · {ui['page']}{pg}"
                    svg = _mark_svg(emb["id"], side, vb, located[side][pg], emb["w"], emb["h"], cap, urgent, _page_bboxes(idxs[side], pg))
                    panes.append(f'<span class="pane"><span class="ph">{escape(cap)}</span>{svg}</span>')

            legend_rows = []
            for side in ("old", "new"):
                if not ids_by[side]:
                    continue
                side_short = ui[side]
                ordered = sorted(
                    ids_by[side],
                    key=lambda nid: (idxs[side].get(nid, {}).get("loc") is None, nums[side][nid], nid),
                )
                chips = []
                for nid in ordered:
                    info = idxs[side].get(nid)
                    lbl = _node_label(idxs[side], nid)
                    loc = info["loc"] if info else None
                    num = nums[side][nid]
                    is_prim = (nid == ids_by[side][0])
                    if loc is None:
                        chips.append(
                            f'<li><span class="chip chip-miss" aria-hidden="true">—</span>'
                            f'<span>{escape(lbl)} — <em>{escape(ui["missing_bbox"])}</em></span></li>'
                        )
                    elif len(loc) == 3:
                        chips.append(
                            f'<li><span class="chip chip-miss" aria-hidden="true">—</span>'
                            f'<span>{escape(lbl)} — <em>{escape(ui["missing_img"])}</em></span></li>'
                        )
                    else:
                        cls = "chip-u" if (is_prim and urgent) else ("chip-p" if is_prim else "chip-s")
                        chips.append(
                            f'<li><span class="chip {cls}">{num}</span>'
                            f'<span>{escape(lbl)} <span class="pg-tag">({ui["page"]}{loc[0]})</span></span></li>'
                        )
                legend_rows.append(f'<div class="leg-row"><span class="leg-side">{escape(side_short)}</span><ul class="leg">{"".join(chips)}</ul></div>')

            cls_card = "card card-u" if urgent else "card"
            fid = f"f-{finding_n}"
            legend_html = f'<div class="legs">{"".join(legend_rows)}</div>' if legend_rows else ""
            cards.append(
                f'<article class="{cls_card}" id="{fid}">'
                f'<h3 class="ft">{escape(text)}</h3>'
                f'<button type="button" class="shot" data-fid="{fid}" '
                f'aria-label="{escape(ui["enlarge"] + ": " + text)}">'
                f'<span class="pair">{"".join(panes)}</span>'
                f'<span class="hint">{escape(ui["enlarge_hint"])}</span>'
                f'</button>'
                f'{legend_html}'
                f'</article>'
            )

        sec_body = "".join(cards) if cards else f'<p class="empty">{escape(t["none"])}</p>'
        body_parts.append(f'<section id="{sec_id}"><h2>{escape(heading)}</h2>{sec_body}</section>')

    for idx_extra, (h, rows) in enumerate(notes(result, lang), 1):
        sid = f"sec-extra-{idx_extra}"
        nav_links.append(f'<a href="#{sid}">{escape(h)}</a>')
        lis = "".join(f'<li>{escape(x)}</li>' for _, x in rows)
        body_parts.append(f'<section id="{sid}"><h2>{escape(h)}</h2><ul class="extra">{lis}</ul></section>')

    defs_imgs = "".join(
        f'<image id="{e["id"]}" href="data:image/png;base64,{e["b64"]}" width="{e["w"]}" height="{e["h"]}"/>'
        for e in pool.values()
    )
    defs_svg = (
        f'<svg class="defs" width="0" height="0" aria-hidden="true" focusable="false"><defs>{defs_imgs}</defs></svg>'
        if defs_imgs else ""
    )

    summary = ui["summary"].format(
        r=len(findings["sec-relief"]),
        i=len(findings["sec-isolation"]),
        s=len(findings["sec-structure"]),
    )

    css = (
        ":root{color-scheme:light}"
        "*,*::before,*::after{box-sizing:border-box}"
        "body{margin:0;background:#fff;color:#111827;font:16px/1.5 system-ui,-apple-system,sans-serif;overflow-x:clip}"
        ".wrap{max-width:1120px;margin:0 auto;padding:24px 16px 48px}"
        "h1{font-size:26px;line-height:1.2;margin:0 0 6px;color:#111827}"
        "h2{font-size:20px;line-height:1.3;margin:30px 0 12px;color:#111827;border-bottom:2px solid #cbd5e1;padding-bottom:6px}"
        "h3.ft{font-size:16px;line-height:1.45;margin:0 0 10px;color:#111827;overflow-wrap:anywhere}"
        ".sum{margin:0 0 12px;font-size:14px;color:#374151}"
        ".note{background:#fff8e1;border:1px solid #9a5b00;border-left:5px solid #9a5b00;padding:10px 14px;margin:0 0 10px;color:#111827;border-radius:4px}"
        ".approx{background:#f1f5f9;border:1px solid #64748b;padding:8px 12px;margin:0 0 12px;font-size:14px;color:#1e293b;border-radius:4px;display:flex;flex-wrap:wrap;gap:6px 16px;align-items:center}"
        ".key-item{display:inline-flex;align-items:center;gap:6px;white-space:nowrap}"
        "nav{display:flex;flex-wrap:wrap;gap:8px;margin:0 0 8px}"
        "nav a{color:#0b4db8;text-decoration:underline;text-underline-offset:3px;font-size:14px;font-weight:600;padding:4px 8px;border:1px solid #cbd5e1;border-radius:4px;background:#fff}"
        "nav a:focus-visible,button:focus-visible{outline:3px solid #0b4db8;outline-offset:2px}"
        ".defs{position:absolute;width:0;height:0;overflow:hidden;pointer-events:none}"
        ".card{border:1px solid #94a3b8;border-radius:6px;padding:14px;margin:0 0 18px;background:#fff}"
        ".card-u{border-color:#b42318;border-left:6px solid #b42318}"
        ".shot{display:block;width:100%;padding:0;border:1px solid #64748b;border-radius:4px;background:#f8fafc;color:inherit;text-align:left;cursor:pointer;font:inherit}"
        ".shot:hover{border-color:#0b4db8}"
        ".pair{display:grid;grid-template-columns:1fr 1fr;gap:10px;padding:10px}"
        ".pane{display:flex;flex-direction:column;min-width:0;background:#fff;border:1px solid #cbd5e1;border-radius:3px;overflow:hidden}"
        ".ph{display:block;padding:5px 8px;font-size:13px;font-weight:600;color:#1e293b;background:#f1f5f9;border-bottom:1px solid #cbd5e1;overflow-wrap:anywhere}"
        ".dwg{display:block;width:100%;height:auto;background:#fff}"
        ".blank{display:flex;align-items:center;justify-content:center;min-height:140px;padding:16px;text-align:center;color:#374151;font-size:14px;background:#f8fafc}"
        ".hint{display:block;padding:5px 10px;font-size:13px;color:#374151;border-top:1px solid #cbd5e1;background:#f8fafc;text-align:right}"
        ".legs{margin:10px 0 0;display:flex;flex-direction:column;gap:6px}"
        ".leg-row{display:flex;flex-wrap:wrap;align-items:flex-start;gap:4px 10px;font-size:14px;color:#1e293b}"
        ".leg-side{font-weight:700;color:#111827;min-width:96px;flex:0 0 auto;padding-top:1px}"
        ".leg{list-style:none;padding:0;margin:0;display:flex;flex-wrap:wrap;gap:5px 16px;flex:1 1 220px;min-width:0}"
        ".leg li{display:flex;align-items:flex-start;gap:6px;max-width:100%;overflow-wrap:anywhere}"
        ".pg-tag{color:#374151;font-size:13px}"
        ".chip{display:inline-flex;align-items:center;justify-content:center;min-width:22px;height:22px;padding:0 5px;border-radius:999px;font-size:12px;font-weight:700;flex:0 0 auto;margin-top:1px}"
        ".chip-u{background:#b42318;color:#fff}"
        ".chip-p{background:#0b4db8;color:#fff}"
        ".chip-s{background:#0f5c5c;color:#fff;border-radius:5px}"
        ".chip-miss{background:#fff;color:#374151;border:1.5px dashed #475569}"
        ".empty{color:#374151;font-size:15px}"
        ".extra{margin:8px 0 0;padding-left:20px;color:#111827;font-size:15px;overflow-wrap:anywhere}"
        ".extra li{margin:4px 0}"
        "dialog{width:min(96vw,1440px);max-width:96vw;max-height:92vh;padding:0;border:2px solid #334155;border-radius:6px;background:#fff;color:#111827;overflow:auto}"
        "dialog:modal{overscroll-behavior:contain}"
        "dialog::backdrop{background:rgba(15,23,42,.58);overflow:hidden;overscroll-behavior:contain}"
        "dialog[open]{display:flex;flex-direction:column}"
        ".dlg-h{display:flex;flex-wrap:wrap;align-items:flex-start;justify-content:space-between;gap:10px;padding:12px 16px;border-bottom:1px solid #cbd5e1;background:#f8fafc}"
        ".dlg-h h2{margin:0;border:0;padding:0;font-size:17px;flex:1 1 260px;overflow-wrap:anywhere}"
        ".dlg-actions{display:flex;gap:8px;flex:0 0 auto}"
        ".btn{font:inherit;font-size:14px;font-weight:600;padding:6px 12px;border:1.5px solid #334155;border-radius:4px;background:#fff;color:#111827;cursor:pointer;min-height:36px}"
        ".btn:hover{border-color:#0b4db8;color:#0b4db8}"
        ".dlg-b{padding:14px 16px;display:grid;grid-template-columns:1fr 1fr;gap:12px}"
        ".dlg-l{padding:0 16px 14px}"
        "@media (max-width:680px){.pair,.dlg-b{grid-template-columns:1fr}.wrap{padding:16px 12px 36px}}"
    )

    js = (
        "(()=>{"
        "const dlg=document.getElementById('zoom'),title=document.getElementById('zoom-title'),"
        "body=document.getElementById('zoom-body'),leg=document.getElementById('zoom-legend'),"
        "modeBtn=document.getElementById('zoom-mode'),closeBtn=document.getElementById('zoom-close');"
        f"const L_FULL={json.dumps(ui['full'])},L_CROP={json.dumps(ui['cropped'])};"
        "let full=false;"
        "function applyMode(){"
        "modeBtn.textContent=full?L_CROP:L_FULL;"
        "modeBtn.setAttribute('aria-pressed',full?'true':'false');"
        "for(const svg of body.querySelectorAll('svg.dwg')){"
        "const cvb=svg.dataset.cropVb.split(' ').map(Number);"
        "const vb=(full?svg.dataset.fullVb:svg.dataset.cropVb).split(' ').map(Number);"
        "svg.setAttribute('viewBox',vb.join(' '));"
        "const oldBox=svg.querySelector('.mk-area');if(oldBox)oldBox.remove();"
        "if(full){const r=document.createElementNS('http://www.w3.org/2000/svg','rect');"
        "r.setAttribute('class','mk-area');r.setAttribute('x',cvb[0]);r.setAttribute('y',cvb[1]);"
        "r.setAttribute('width',cvb[2]);r.setAttribute('height',cvb[3]);"
        "r.setAttribute('fill','none');r.setAttribute('stroke','#0b4db8');"
        "r.setAttribute('stroke-width',Math.max(8,vb[2]*.0035));"
        "r.setAttribute('stroke-dasharray',`${vb[2]*.012} ${vb[2]*.007}`);"
        "svg.appendChild(r);}"
        "const s=vb[2],sw=Math.max(2,s*.0058),minR=s*(full?.012:.019),br=s*(full?.016:.026),fs=s*(full?.021:.032);"
        "const placed=[];"
        "for(const g of svg.querySelectorAll('g.mk')){"
        "const cx=+g.dataset.cx,cy=+g.dataset.cy,isRect=g.dataset.rect==='1';"
        "const origRx=+g.dataset.rx,origRy=+g.dataset.ry;"
        "const rx=isRect?origRx:Math.max(origRx,minR),ry=isRect?origRy:Math.max(origRy,minR);"
        "const bg=g.querySelector('.mk-bg'),fg=g.querySelector('.mk-fg'),b=g.querySelector('.mk-b'),tx=g.querySelector('.mk-t');"
        "if(isRect){for(const el of [bg,fg]){el.setAttribute('x',cx-rx);el.setAttribute('y',cy-ry);el.setAttribute('width',2*rx);el.setAttribute('height',2*ry);}}"
        "else{for(const el of [bg,fg]){el.setAttribute('rx',rx);el.setAttribute('ry',ry);}}"
        "bg.setAttribute('stroke-width',sw*2);fg.setAttribute('stroke-width',sw);"
        "if(g.dataset.primary==='0')fg.setAttribute('stroke-dasharray',`${(s*.019).toFixed(1)} ${(s*.011).toFixed(1)}`);"
        "let bx=+b.dataset.ox,by=+b.dataset.oy;"
        "if(full){const cands=[[cx-rx-br*.8,cy],[cx+rx+br*.8,cy-ry-br*.5],[cx+rx+br*.8,cy+ry+br*.5],[cx-rx-br*.8,cy-ry-br*.5],[cx,cy-ry-br*1.1],[cx,cy+ry+br*1.1]];"
        "const m=br*1.15;let pick=null;"
        "for(const [px0,py0] of cands){const px=Math.min(Math.max(px0,vb[0]+m),vb[0]+vb[2]-m),py=Math.min(Math.max(py0,vb[1]+m),vb[1]+vb[3]-m);"
        "if(!placed.some(([qx,qy])=>Math.hypot(px-qx,py-qy)<br*2.25)){pick=[px,py];break;}}"
        "if(!pick)pick=[Math.min(Math.max(cx+rx+br*.8,vb[0]+m),vb[0]+vb[2]-m),Math.min(Math.max(cy-ry-br*.5,vb[1]+m),vb[1]+vb[3]-m)];"
        "[bx,by]=pick;placed.push(pick);}"
        "if(b.localName==='circle'){b.setAttribute('cx',bx);b.setAttribute('cy',by);b.setAttribute('r',br);}"
        "else{b.setAttribute('x',bx-br);b.setAttribute('y',by-br);b.setAttribute('width',2*br);b.setAttribute('height',2*br);b.setAttribute('rx',br*.38);}"
        "b.setAttribute('stroke-width',sw*.75);"
        "tx.setAttribute('x',bx);tx.setAttribute('y',by+fs*.35);tx.setAttribute('font-size',fs);"
        "}}}"
        "function openCard(btn){"
        "const art=btn.closest('article');full=false;"
        "title.textContent=art.querySelector('h3.ft').textContent;"
        "body.replaceChildren();leg.replaceChildren();"
        "for(const p of btn.querySelectorAll('.pane')){"
        "const c=p.cloneNode(true);"
        "for(const b of c.querySelectorAll('.mk-b')){"
        "if(b.localName==='circle'){b.dataset.ox=b.getAttribute('cx');b.dataset.oy=b.getAttribute('cy');}"
        "else{b.dataset.ox=+b.getAttribute('x')+ +b.getAttribute('width')/2;b.dataset.oy=+b.getAttribute('y')+ +b.getAttribute('height')/2;}}"
        "body.appendChild(c);}"
        "const ul=art.querySelector('div.legs');if(ul)leg.appendChild(ul.cloneNode(true));"
        "applyMode();dlg.showModal();}"
        "for(const btn of document.querySelectorAll('button.shot'))btn.addEventListener('click',()=>openCard(btn));"
        "modeBtn.addEventListener('click',()=>{full=!full;applyMode();});"
        "closeBtn.addEventListener('click',()=>dlg.close());"
        "if(!('closedBy' in HTMLDialogElement.prototype)){"
        "const out=(e)=>{const r=dlg.getBoundingClientRect();return e.clientX<r.left||e.clientX>r.right||e.clientY<r.top||e.clientY>r.bottom;};"
        "let pd=false;dlg.addEventListener('pointerdown',e=>{pd=out(e);});"
        "dlg.addEventListener('pointerup',e=>{if(pd&&out(e))dlg.close();});}"
        "})();"
    )

    return (
        f'<!DOCTYPE html><html lang="{lang}"><head><meta charset="utf-8">'
        f'<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<title>{escape(t["title"])}</title><style>{css}</style></head>'
        f'<body>{defs_svg}<div class="wrap">'
        f'<header><h1>{escape(t["title"])}</h1>'
        f'<p class="sum">{escape(summary)}</p>'
        f'{"".join(f"<p class=sum>{escape(x)}</p>" for x in drawings(result, lang))}'
        f'<p class="note">{escape(t["note"])}</p>'
        f'<p class="approx"><span>{escape(ui["approx"])}</span>'
        f'<span class="key-item"><span class="chip chip-u" aria-hidden="true">1</span>{escape(ui["legend_urgent"])}</span>'
        f'<span class="key-item"><span class="chip chip-p" aria-hidden="true">1</span>{escape(ui["legend_primary"])}</span>'
        f'<span class="key-item"><span class="chip chip-s" aria-hidden="true">2</span>{escape(ui["legend_related"])}</span>'
        f'</p>'
        f'<nav aria-label="{escape(ui["jump"])}">{"".join(nav_links)}</nav></header>'
        f'<main>{"".join(body_parts)}</main></div>'
        f'<dialog id="zoom" closedby="any" aria-labelledby="zoom-title">'
        f'<div class="dlg-h"><h2 id="zoom-title"></h2>'
        f'<div class="dlg-actions">'
        f'<button type="button" class="btn" id="zoom-mode" aria-pressed="false">{escape(ui["full"])}</button>'
        f'<button type="button" class="btn" id="zoom-close" autofocus>{escape(ui["close"])}</button>'
        f'</div></div>'
        f'<div class="dlg-b" id="zoom-body"></div>'
        f'<div class="dlg-l" id="zoom-legend"></div>'
        f'</dialog>'
        f'<script>{js}</script></body></html>\n'
    )
