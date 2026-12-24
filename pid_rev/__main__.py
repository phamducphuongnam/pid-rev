# Copyright (C) 2026 Phạm Đức Phương Nam
# SPDX-License-Identifier: Apache-2.0
"""Compare two revisions of a P&ID: what does the change do to relief paths and isolation points?"""
import argparse
import json
import pathlib
import sys

from . import compare, load
from .picture import picture_html
from .report import T, drawings, html, lines


def main(argv=None):
    p = argparse.ArgumentParser(prog="pid-rev", description=__doc__, epilog="OLD and NEW: graph.json from pid-to-kg, or a DEXPI / Proteus XML file.")
    p.add_argument("old")
    p.add_argument("new")
    p.add_argument("-o", metavar="report.html", help="write a report page")
    p.add_argument("--pages", nargs=2, metavar=("OLD_PAGES", "NEW_PAGES"), help="the pid-to-kg page image folders: the report then shows every finding on both drawings")
    p.add_argument("--json", metavar="FILE", help="write the full result")
    p.add_argument("--lang", choices=("en", "vi"), default="en")
    a = p.parse_args(argv)
    if a.pages:
        if not a.o: p.error("--pages needs -o")
        if any(pathlib.Path(x).suffix.lower() == ".xml" for x in (a.old, a.new)): p.error("--pages needs graph.json: this tool does not read symbol positions from XML")
        for x in a.pages:
            if not next(pathlib.Path(x).glob("page_*/page.png"), None): p.error("%s: no page_NN/page.png in this folder" % x)
    try:
        r = compare(load(a.old), load(a.new))
        if a.json: pathlib.Path(a.json).write_text(json.dumps({"note": T[a.lang]["note"], **r}, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        if a.o: pathlib.Path(a.o).write_text(picture_html(r, a.old, a.new, *a.pages, a.lang) if a.pages else html(r, a.lang), encoding="utf-8")
    except (OSError, ValueError) as e:
        print("pid-rev: %s" % e, file=sys.stderr)
        return 2
    for x in drawings(r, a.lang): print(x)
    for head, rows in lines(r, a.lang):
        print("\n" + head)
        for urgent, text in rows: print("  " + ("! " if urgent else "- ") + text)
    print("\n" + T[a.lang]["note"])
    return 0


if __name__ == "__main__": sys.exit(main())
