---
name: pid-rev
license: Apache-2.0
description: Compares two revisions of a P&ID and lists what the change does to relief paths and isolation points. Use when the user has an old and a new revision of a P&ID (PDF, scan, DEXPI or a pid-to-kg graph.json) and asks what changed, whether equipment still has an open path to its relief valve, which isolation valves changed, or wants a drawing check for a management of change (MOC) or HAZOP review.
---

# Compare two P&ID revisions

A script does the comparison. You prepare its two inputs, run it, check its findings on the drawings and report them. You never decide a relief or isolation state yourself.

`<skill>` is the folder this file is in. Python 3.10+ is enough; there is nothing to install.

## 1. Get one graph per revision
- **`graph.json` from pid-to-kg, or DEXPI XML from the CAD system:** use it as it is. DEXPI is the better source: nothing has to be read from an image.
- **PDF or scan:** use the `pid-to-kg` skill (https://github.com/ScottDuncanAI/PID-to-Knowledge-Graph), once per revision, in two separate work folders. If it is not installed, ask the user to install it.
  Read the two revisions **independently**: do not open the first reading while doing the second, and do not copy from it. A copied reading hides changes.
  Finish pid-to-kg's own QA loop for both before comparing.

Check the title blocks: the script prints them when the reader recorded them. If the drawing numbers differ, or you cannot tell which revision is older, ask.

## 2. Run
```
cd <skill>
python3 -m pid_rev OLD NEW -o report.html --json result.json
```
Use absolute paths. With two pid-to-kg readings, add `--pages OLD_PAGES NEW_PAGES` (the `pages` folders in its work folders): the report then marks every finding on both drawings. `python3 -m pid_rev --help` lists the other options.

## 3. Check every finding on the drawings
Take the lists in `result.json` in this order: `relief`, `discharge`, `new_items`, `trapped`, `isolation`, `structure`. For each finding look at the place on **both** drawings. `marks` holds the item ids to look for; with `--pages` the report shows the places side by side.
- `trapped` is a piece of pipe that closed valves can now shut in, with no relief device on it. The drawing does not say whether it holds liquid or can warm up: ask the engineer.
- Check the valve, its normal position, and the line number on each side of a relief valve.
- Misread: correct that reading in pid-to-kg, rebuild, run again. A DEXPI file is corrected in the CAD system. Never edit `result.json`.
- Still unclear: keep the finding and tell the user what you could not read.
- `"sure": false` means that a reading with low confidence, or a line that leaves the drawing, is involved. Follow that branch on the drawing. Look also at everything under "Not checked" and "Reading warnings".

Do not drop a finding because it looks unimportant.

## 4. Report
Relief findings first: which equipment, which side, before, after, which valve, which line. Then pipe that can be shut in without relief. Then isolation points. Then the other changes, briefly. Give the path of the report.

- Write "to check", not "unsafe" and not "safe". An empty list means nothing was found on these drawings, not that the change is safe.
- State what is not covered: relief sizing, valve positions in the field, interlocks, locks that are not drawn, electrical and other energy sources.
- A qualified engineer decides. Say so once.
