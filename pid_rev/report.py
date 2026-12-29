# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Plain wording of a comparison, English or Vietnamese, and one light HTML page."""
import collections
import re
from html import escape

from .graph import MACHINE, POSITIVE, role

T = {
    "en": {
        "indirect": "{}: path before {}, now {}",
        "title": "P&ID revision check", "relief": "Relief paths to check", "iso": "Isolation points to check", "str": "What changed on the drawing", "no": "Not checked",
        "none": "Nothing found.",
        "note": "Draft for an engineer to check. Topology read from the two drawings only: no relief sizing, no field valve positions, no electrical or other energy sources. An empty list is not a clearance.",
        "open": "open path to a relief device", "blockable": "relief path passes valves that can be shut", "closed": "relief path passes a valve drawn closed", "no_path": "no relief path found on the drawing",
        "was": "before:", "now": "now:", "via": "valves on the path", "via_to": "valves on the path to {}", "for": "for {}", "unsure": "rests on an uncertain reading or on a line that leaves the drawing", "side_gone": "the line on this side is gone", "also": "also drawn closed, on another way",
        "device": "relief device was {}, now {}", "other": "{}: direct path before {}, now {}", "other_sure": "{}: direct path before {}, now {} on confirmed lines", "s_open": "open", "s_blockable": "through valves that can be shut", "s_closed": "through a closed valve", "s_more": "through more closed valves", "s_none": "gone",
        "doubt": "the better way rests on an unconfirmed line; on confirmed lines only: {}",
        "out": "way out of the relief device", "o_open": "open", "o_blockable": "through valves that can be shut", "o_closed": "through a valve drawn closed", "o_none": "not found on the drawing", "new_device": "new relief device",
        "new_item": "new on the drawing", "trapped": "piping can now be shut in by {}, with no relief device on it", "around": "around {}", "one_way": "one way",
        "drop": "no longer the first manual valve of a branch", "add": "new first manual valve of a branch", "gap": "no manual valve any more on the way to", "closedgap": "manual valve now on the way to", "blind": "a blind was replaced by a valve",
        "far_gone": "no relief path left; before, only through more than 3 valves", "far": "relief device only reachable through more than 3 valves, path got better", "far_worse": "relief device only reachable through more than 3 valves, path got worse",
        "re": "same valve description, but a valve on this line was added or removed: check which one to lock",
        "drawings": ("Old drawing", "New drawing"), "warn": "Reading warnings: {} in the old revision, {} in the new", "more": "... and {} more",
        "why": {"no_service": "the service of its lines is not on the drawing, so its pressure sides cannot be told apart",
                "one_service": "two lines in and two lines out carry the same service, so its pressure sides cannot be told apart",
                "unconfirmed_path": "its relief path in the new revision rests on an unconfirmed reading",
                "unconfirmed_out": "the way out of this relief device in the new revision rests on an unconfirmed reading or on a line that leaves the drawing",
                "nothing_in_common": "the two drawings have no equipment in common: relief paths and isolation points were not compared",
                "trapped_unsure": "piping between these can now be shut in, unless the unconfirmed relief device or line on it is real"}},
    "vi": {
        "indirect": "{}: đường trước {}, nay {}",
        "title": "Soát hai phiên bản P&ID", "relief": "Đường tới van an toàn cần kiểm", "iso": "Điểm cô lập cần kiểm", "str": "Thay đổi trên bản vẽ", "no": "Chưa kiểm được",
        "none": "Không thấy mục nào.",
        "note": "Bản nháp để kỹ sư kiểm. Chỉ dựa vào đường nối đọc từ hai bản vẽ: không tính cỡ van an toàn, không biết vị trí van ngoài hiện trường, không xét điện và nguồn năng lượng khác. Danh sách trống không có nghĩa là an toàn.",
        "open": "đường tới van an toàn thông suốt", "blockable": "đường tới van an toàn đi qua van có thể đóng", "closed": "đường tới van an toàn đi qua van đang vẽ đóng", "no_path": "không thấy đường tới van an toàn trên bản vẽ",
        "was": "trước:", "now": "nay:", "via": "van trên đường", "via_to": "van trên đường tới {}", "for": "cho {}", "unsure": "dựa vào phần đọc chưa chắc hoặc đường ống đi ra ngoài bản vẽ", "side_gone": "đường ống ở phía này không còn", "also": "van khác cũng đang vẽ đóng, trên đường khác",
        "device": "van an toàn trước là {}, nay là {}", "other": "{}: đường nối trực tiếp trước {}, nay {}", "other_sure": "{}: đường nối trực tiếp trước {}, nay {} nếu chỉ tính đường đã xác nhận", "s_open": "thông suốt", "s_blockable": "đi qua van có thể đóng", "s_closed": "đi qua van đang đóng", "s_more": "đi qua nhiều van đóng hơn", "s_none": "không còn",
        "doubt": "đường tốt hơn dựa vào một đường nối chưa xác nhận; nếu chỉ tính đường đã xác nhận: {}",
        "out": "đường xả ra của van an toàn", "o_open": "thông suốt", "o_blockable": "đi qua van có thể đóng", "o_closed": "đi qua van đang vẽ đóng", "o_none": "không thấy trên bản vẽ", "new_device": "van an toàn mới",
        "new_item": "mới có trên bản vẽ", "trapped": "có đoạn ống nay có thể bị nhốt kín bởi {}, trên đó không có van an toàn", "around": "quanh {}", "one_way": "một chiều",
        "drop": "không còn là van tay đầu nhánh", "add": "van tay đầu nhánh mới", "gap": "không còn van tay trên đường tới", "closedgap": "nay đã có van tay trên đường tới", "blind": "một bích chặn bị thay bằng van",
        "far_gone": "không còn đường tới van an toàn; trước đây chỉ tới được qua hơn 3 van", "far": "chỉ tới được van an toàn qua hơn 3 van, đường đi tốt hơn trước", "far_worse": "chỉ tới được van an toàn qua hơn 3 van, đường đi xấu hơn trước",
        "re": "mô tả van không đổi nhưng tuyến này có van được thêm hoặc bớt: kiểm lại phải khoá van nào",
        "drawings": ("Bản vẽ cũ", "Bản vẽ mới"), "warn": "Cảnh báo khi đọc: {} ở bản cũ, {} ở bản mới", "more": "... và {} mục nữa",
        "why": {"no_service": "bản vẽ không ghi lưu chất của các đường ống nên không tách được các phía áp lực",
                "one_service": "hai đường vào và hai đường ra ghi cùng một lưu chất nên không tách được các phía áp lực",
                "unconfirmed_path": "đường tới van an toàn ở bản mới dựa vào phần đọc chưa được xác nhận",
                "unconfirmed_out": "đường xả ra của van an toàn này ở bản mới dựa vào phần đọc chưa được xác nhận hoặc đường ống đi ra ngoài bản vẽ",
                "nothing_in_common": "hai bản vẽ không có thiết bị chung: chưa so đường tới van an toàn và điểm cô lập",
                "trapped_unsure": "đoạn ống giữa các van này nay có thể bị nhốt kín, trừ khi van an toàn hoặc đường ống chưa xác nhận trên đó là có thật"}},
}

# Fixed words inside a finding. Whole words only, so that a tag such as "added_valve" or "X-lost" stays as printed.
VI = [("turned around", "đảo chiều"), ("line number", "đổi số tuyến"), ("relief device", "van an toàn"), ("at", "tại"), ("untagged valve added", "thêm van không mã"), ("untagged valve removed", "bỏ van không mã"), ("untagged valve position", "đổi vị trí van không mã"), ("renumbered?", "có thể chỉ đổi mã"),
      ("connections", "đổi đường nối"), ("position", "đổi vị trí van"), ("untagged", "van không mã, loại"), ("removed", "bỏ"), ("added", "thêm"), ("gained", "thêm nối"), ("lost", "mất nối"), ("drawn closed", "vẽ đóng"), ("drawn", "vẽ"), ("closed", "đóng"), ("open", "mở"),
      ("kind", "loại"), ("manual valve", "van tay"), ("gate valve", "van cổng"), ("ball valve", "van bi"), ("on line", "trên tuyến"), ("line", "tuyến"), ("old", "trước"), ("new", "nay"), ("between", "giữa"),
      ("globe valve", "van cầu"), ("butterfly valve", "van bướm"), ("check valve", "van một chiều"), ("control valve", "van điều khiển"), ("relief valve", "van an toàn"), ("rupture disc", "đĩa nổ")]
VI += [("untagged " + a, b + " không mã") for a, b in VI if b.startswith(("van ", "đĩa ")) and "không mã" not in b] + [("locked open", "khoá mở"), ("locked closed", "khoá đóng"), ("unnamed end", "đầu không tên")]
VI.sort(key=lambda p: -len(p[0]))      # longest first
WORDS = re.compile(r"(?<![\w-])(%s)(?![\w-])" % "|".join(re.escape(a) for a, _ in VI))
MAX_WARNINGS = 10

SECTIONS = (("relief", ("relief", "discharge", "new_items", "trapped")), ("iso", ("isolation",)), ("str", ("structure",)))


def joined(xs): return "; ".join(("%d × " % n if n > 1 else "") + x for x, n in collections.Counter(xs).items())


def _words(x, lang): return WORDS.sub(lambda m: dict(VI)[m.group()], x) if lang == "vi" else x


def _label(x, lang):
    """A tag stays as printed; the description of an untagged valve is translated."""
    return _words(x, lang) if x and x.startswith("untagged ") else x


def row(key, x, lang="en"):
    """(urgent, text) of one finding. key: the list it comes from in the result of compare()."""
    t = T[lang]
    tail = "" if x.get("sure", True) else " (%s)" % t["unsure"]
    side = " [%s]" % x["side"] if x.get("side") else ""
    say_state = lambda s: t["no_path" if s == "none" else s]
    to = x.get("new_device") if key in ("relief", "new_items") else None
    listed = lambda xs: joined([_label(v, lang) for v in xs])
    via = "; %s: %s" % (t["via_to"].format(_label(to, lang)) if to else t["via"], listed(x["valves"])) if x.get("valves") else ""
    doubt = lambda say: "; " + t["doubt"].format(say(x["if_unconfirmed_is_wrong"])) if x["if_unconfirmed_is_wrong"] else ""
    if key == "relief":
        parts = []
        if x["old"] != x["new"] or not (x["others"] or x["if_unconfirmed_is_wrong"]): parts.append("%s %s; %s %s%s" % (t["was"], say_state(x["old"]), t["now"], say_state(x["new"]), via))
        elif via: parts.append(via[2:])
        if x.get("also_closed"): parts.append("%s: %s" % (t["also"], listed(x["also_closed"])))
        if x["side_gone"]: parts.append(t["side_gone"])
        if not x["same_device"]: parts.append(t["device"].format(_label(x["old_device"], lang), _label(x["new_device"], lang)))
        def wording(o):
            if o.get("indirect"): return "indirect"
            return "other_sure" if o.get("confirmed_only") else "other"
        for o, n in collections.Counter((o["device"], o["old"], o["new"], listed(o["valves"]), wording(o)) for o in x["others"]).items():
            parts.append(("%d × " % n if n > 1 else "") + t[o[4]].format(_label(o[0], lang), t["s_" + o[1]], t["s_more" if o[1] == o[2] else "s_" + o[2]]) + (" (%s)" % o[3] if o[3] else ""))
        return x["worse"], "%s%s: %s%s%s" % (x["tag"], side, "; ".join(parts), doubt(say_state), tail)
    if key == "discharge":
        was = "%s %s; " % (t["was"], t["o_" + x["old"]]) if x["old"] else ""
        serves = " (%s)" % t["for"].format(", ".join(x["serves"])) if x["serves"] else ""
        return x["worse"], "%s%s: %s%s: %s%s %s%s%s%s" % (_label(x["tag"], lang), serves, "" if x["old"] else t["new_device"] + ", ", t["out"], was, t["now"], t["o_" + x["new"]], via, doubt(lambda s: t["o_" + s]), tail)
    if key == "new_items": return "closed" in (x["new"], x["if_unconfirmed_is_wrong"]) or x["kind"] in POSITIVE or (x["new"] == "none" and x["kind"] not in MACHINE), "%s%s: %s; %s%s%s" % (x["tag"], side, t["new_item"], say_state(x["new"]), via, doubt(say_state) + tail)
    if key == "trapped":
        valves = "; ".join(_label(v, lang) + (" (%s)" % t["one_way"] if v in x["one_way"] else "") for v in x["valves"])
        return False, t["trapped"].format(valves) + (" (%s)" % t["around"].format(", ".join(x["around"])) if x["around"] else "") + (" [%s]" % ", ".join(x["lines"]) if x["lines"] else "") + tail
    if key == "isolation":
        parts = ["%s: %s" % (t[k], listed(x[f])) for k, f in (("add", "add"), ("drop", "drop"), ("gap", "open_new"), ("closedgap", "open_gone")) if x[f]]
        return x["worse"], "%s: %s%s" % (x["tag"], "; ".join(parts + [t["re"]] * x["recheck"] + [t["blind"]] * x["blind_lost"]), tail)
    raw = ("line", "between", "lost", "gained")
    asis = x["change"] in ("renumbered?", "line number")
    show = lambda k, v: [_label(w, lang) for w in v] if k in ("at", "relief_device") else v if k == "tag" or k in raw or asis else [w.replace("_", " ") for w in v]
    parts = []
    for k, v in x.items():
        if k in ("change", "marks") or not v or k == "at" and x.get("relief_device") == v: continue
        v = (" | " if k == "between" else " / ").join(show(k, v if isinstance(v, list) else [v]))
        parts.append(v if k == "tag" else "%s %s" % (_words(k.replace("_", " "), lang), v if k in raw + ("at", "relief_device") or asis else _words(v, lang)))
    gone = x["change"] in ("removed", "untagged valve removed", "kind") and "relief" in (role(x.get("kind")), role(x.get("old")))
    unlocked = "position" in x["change"] and "locked" in x["old"] and "locked" not in x["new"]
    return gone or unlocked or x["change"] == "turned around" or bool(x.get("relief_device")), _words(x["change"], lang) + ": " + ", ".join(parts)


def lines(r, lang="en", limit=MAX_WARNINGS):
    """[(heading, [(urgent, text)])]"""
    t, out = T[lang], []
    for name, keys in SECTIONS:
        rows = [row(k, x, lang) for k in keys for x in r.get(k, ()) if not (k == "relief" and x["far"])]
        if name == "relief":
            far = [x for x in r["relief"] if x["far"]]
            for head, worse in (("far_gone", True), ("far_worse", True), ("far", False)):
                tags = {x["tag"] for x in far if (head == "far_gone") == (x["new"] == "none") and x["worse"] == worse}
                if tags: rows.append((worse, "%s: %s" % (t[head], ", ".join(sorted(tags)))))
        rows.sort(key=lambda pair: not pair[0])
        out.append((t[name], [(u, ("%d × " % n if n > 1 else "") + x) for (u, x), n in collections.Counter(rows).items()] or [(False, t["none"])]))
    return out + notes(r, lang, limit)


def drawings(r, lang="en"):
    """The two title blocks, when the reader recorded them: to see that the right drawings were compared."""
    return ["%s: %s" % (head, "; ".join(r["drawings"][k])) for head, k in zip(T[lang]["drawings"], ("old", "new")) if r.get("drawings", {}).get(k)]


def notes(r, lang="en", limit=None):
    """The sections that are not findings: what was not checked, and what the reader warned about."""
    t, out, why = T[lang], [], collections.defaultdict(list)
    for x in r["not_checked"]: why[x["why"]].append(x["tag"])
    if why: out.append((t["no"], [(False, ", ".join(filter(None, tags)) + ": " * any(tags) + t["why"][k]) for k, tags in why.items()]))
    old, new = r["warnings"]["old"], r["warnings"]["new"]
    if old or new:
        rows = [("%d × " % n if n > 1 else "") + x for x, n in collections.Counter(new + old).items()]
        out.append((t["warn"].format(len(old), len(new)), [(False, x) for x in rows[:limit] + ([t["more"].format(len(rows) - limit)] if limit and len(rows) > limit else [])]))
    return out


STYLE = """:root{color-scheme:light}
body{background:#fff;color:#1f2933;font:16px/1.55 system-ui,sans-serif;max-width:860px;margin:32px auto;padding:0 20px;overflow-wrap:anywhere}
h1{font-size:26px}h2{font-size:18px;margin-top:28px}li{margin:6px 0}
.w{border-left:4px solid #b42318;padding-left:10px;list-style:none;margin-left:-14px}
.n{background:#fff7e0;border:1px solid #b98900;padding:10px 14px}"""


def html(r, lang="en"):
    t = T[lang]
    item = lambda urgent, x: "<li%s>%s</li>" % (' class="w"' if urgent else "", escape(x))
    body = "".join("<h2>%s</h2><ul>%s</ul>\n" % (escape(h), "".join(item(*x) for x in rows)) for h, rows in lines(r, lang, None))
    return ('<!DOCTYPE html><html lang="%s"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>%s</title><style>%s</style></head>\n<body><h1>%s</h1>%s<p class="n">%s</p>\n%s</body></html>\n'
            % (lang, escape(t["title"]), STYLE, escape(t["title"]), "".join("<p>%s</p>" % escape(x) for x in drawings(r, lang)), escape(t["note"]), body))
