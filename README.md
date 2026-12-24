# pid-rev

**A P&ID was revised. Does every vessel still have an open path to its relief valve?**

pid-rev helps an engineer review a drawing change. Give it the old and the new revision. It lists what the change did to **relief paths** and **isolation points**, and shows each finding on both drawings.

![Twenty seconds: the old drawing, the new drawing with four more ball valves, the command, and the report that marks the finding on both](docs/demo.gif)

In this simulated example, ball valves were added around two reboilers. A drawing diff shows four new valves. pid-rev says that the standby reboiler is now cut off from the relief valve by a valve drawn closed, that the running one can be cut off, and by which valve.

## Try it
Python 3.10 or newer. Nothing else to install.
```
git clone https://github.com/phamducphuongnam/pid-rev && cd pid-rev
python3 -m pid_rev examples/rev_a.json examples/rev_b.json -o report.html --pages examples/pages/rev_a examples/pages/rev_b
```
Open `report.html`. It is one file with no links to outside, so it can be mailed or archived as it is.

![Report: ball valves were added around two reboilers; the finding is marked on the old and the new drawing](docs/report.png)

`python3 -m pid_rev examples/rev_a.xml examples/rev_b.xml` runs the same example from DEXPI files. Those files do not carry the closed positions or the tag of the relief valve, so the finding is weaker: valves that *can be shut* instead of a valve *drawn closed*.

`pip install .` adds the command `pid-rev`. On Windows, write `python` for `python3`.

**Status: 0.1, a first public version.** No independent engineer has scored it yet: see [What has been checked](#what-has-been-checked).

## What it reports
| Section | A finding is |
|---|---|
| Relief paths | equipment whose best path to a relief device got worse or better: open, through valves that can be shut, through a closed valve, or none |
| | equipment that lost one of several relief devices, even if another one remains |
| | a relief device whose discharge path is now valved, closed or cut, also behind a flare header or knockout drum |
| | new equipment without an open relief path |
| | piping that valves can now shut in on all sides, with no relief device on it: for example a pump between a new check valve and its block valve |
| Isolation points | equipment whose first manual valve on a branch changed, or that now has a branch with no manual valve; a blind replaced by a valve |
| What changed | tagged items added, removed, renumbered, reconnected or drawn in another normal position, including a lock or car seal that is no longer drawn; a check valve or relief device that points the other way; a changed line number, marked when it is beside a relief device; valves and relief devices without a tag that were added, removed or drawn in another position |
| Not checked | places where the drawing does not say enough |

Findings that make things worse come first and are marked `!`. A finding that rests on an uncertain reading says so.

## Input
| Source | How |
|---|---|
| **DEXPI 2.0.1 XML** | pass the `.xml` file |
| Proteus XML (older DEXPI) | pass the `.xml` file. Tried on the 220 public DEXPI training files, written by several CAD systems: small drawings, not plant drawings. Every CAD system writes this file in its own way, and some write a check valve as another valve: check valves and lines against the drawing |
| PDF or scan | first read it with another tool, for example [PID-to-Knowledge-Graph](https://github.com/ScottDuncanAI/PID-to-Knowledge-Graph), then pass its `graph.json` |
| Your own reader | build the small dictionary described, with an example, in [`pid_rev/graph.py`](pid_rev/graph.py) and call `pid_rev.compare(old, new)` |

**Where do I get such a file?** Ask whoever runs your P&ID software for a DEXPI or Proteus XML export of both revisions. Not every program or version has one. If there is none, use the PDF route in the table. pid-rev itself does not open PDF, image or DWG files.

`--pages` needs `graph.json`, because the positions of the symbols come from there.

## Use it from an AI agent
The repository is also an agent skill: [`SKILL.md`](SKILL.md). The agent reads the drawings, runs the script and checks each finding on the image. No model decides a relief or isolation state. The same input gives the same answer.

## How it decides
- Pressure travels both ways in a pipe, and one way through a check valve. It does not pass a pump or a compressor.
- It passes a vessel. It passes an exchanger or a filter only between lines with the same service (fluid) name.
- A relief valve protects only what reaches its **inlet**.
- Any manual or powered valve can be shut. A valve drawn closed is closed.
- Isolation points are the first manual valves on each branch. A control valve, a motor valve and a three-way valve can be shut, but are not isolation points.
- A blind is closed unless the drawing says otherwise. A spectacle blind with no position drawn is not confirmed.

## Limits
- **Topology from the drawing only.** No relief sizing, no set pressures, no valve positions in the field, no interlocks, no electrical or other energy sources.
- **Piping that can be shut in is a list to check, not a hazard by itself.** The drawing does not say whether liquid stays in it or whether it can warm up. Every valve counts as one that can be shut, so on a drawing with many valves many new valves give such a finding. Vessels count as a way out here, and so does an exchanger whose lines have no service (fluid) name. A relief device behind a pump does not count. Where both sides of a valve lead to the same equipment, a finding can be missing.
- **If the reader missed a valve, this tool cannot know.** Uncertain readings are marked. A confident misreading is not.
- Of several paths to a relief device, the finding names the valves on the best one. If that one is closed, it also names closed valves that block other paths, but not always all of them: a valve is left out when another closed valve behind it is named or is already on the best path. Other paths that can only be shut are not listed. For new equipment and for discharge paths, only the best path is described.
- A path to a relief device may run through a control valve or an orifice. Whether that is acceptable protection is for the engineer.
- A three-way valve under two relief valves is read as a valve that can be shut, even if it is a changeover valve that always leaves one side open.
- An exchanger drawn with only one line in and one line out, both with the same service name, is read as one side.
- A relief valve with no outlet drawn is not a finding by itself. It becomes one when its outlet changes, or when a new relief valve discharges through a valve.
- Isolation lists stop at relief devices, so a flare header is not listed as a source of back pressure.
- A line that rests on an unconfirmed reading never hides a confirmed valve, but the report can then name two states for one item.
- A tee redrawn onto a nozzle counts as a changed connection of the items beside it.
- A check valve that was turned around is not seen when both its sides lead to the same equipment.
- **Pipe size is seen only as part of a printed line number.** pid-rev says that the number changed, not whether the new size is enough. A reducer drawn without a new line number is not seen as a size change.
- A lost lock or car seal is seen only if the input records locks. The `graph.json` of PID-to-Knowledge-Graph has open and closed only.
- Renumbered items are recognised only when what they are joined to did not change. The report marks them with a question mark.
- **An empty list is not a clearance. A qualified engineer decides.**

## What has been checked
| Check | Result | What it does not show |
|---|---|---|
| One real P&ID (OPEN 100, PID 210) *, read from its image twice by separate AI readers | no finding, although the two readings differ in small ways: 4 lines are unconfirmed in one of them | one sheet, clear print |
| The same sheet with 3 edits, read by a third AI reader who was not told | all 3 found, the relief path first, nothing extra | the edits are ours, not a real revision |
| The same readings through DEXPI files | the same relief change, two added valves and one removed valve | the files come from the same tool, not from a CAD system, and lose the tag of the relief valve and the off-page warnings |
| 98 valves on 3 real sheets (PID2Graph OPEN100), read from the images by AI readers who did not see the labels | all 98 found, nothing extra; 2 further labels turned out to be instruments, not valves | only whether a valve was seen, not its position, tag or piping; clear prints; one AI model; not the full PDF route |
| 220 public DEXPI training files (Proteus XML) from several CAD systems | all are read; every valve that the file joins to a pipe is on that pipe; one drawing was also compared with its picture by eye | small training drawings, not plant drawings |
| 12 real sheets (PID2Graph OPEN100 labels), 1,016 valve changes | 0 of 26,296 relief states differ from a second calculation; 0 false alarms on 72 redraws | the data has no tags, arrows or relief labels; the test adds one relief device per sheet; the second calculation was written by the same author |
| 25,000 pairs of small random plants, checked against a second calculation that shares no code with this one | 0 differences in relief paths, ways out and isolation points | written by an AI model from these rules, so it shares their mistakes; flare headers are not covered |
| 60,000 small random plants with one change each, checked for piping that can be shut in against a second calculation | every shut-in pipe agrees; which of them are new agrees in all 22,434 plants where piping became shut in | the second calculation was written by the same AI model; no engineer has checked these findings |
| 40 cases with answers written by another AI model from the rules above | 40 of 40 agree | it checks the code, not whether the rules match practice, and covers relief paths and isolation points only |

\* This sheet and its readings are not in the repository, because it is not clear under which license they may be passed on. You cannot repeat these three checks from here. You can repeat the others; the data of the 12 sheets is a separate download.

**No independent engineer has scored it yet.** If you review P&IDs, [`docs/engineer_test.html`](docs/engineer_test.html) has 12 short cases. It runs in the browser and saves your answers to a file. Please open an issue with it, above all where you disagree.

## Run the checks
Each rule and each past defect has its own small test in [`tests/test_findings.py`](tests/test_findings.py).
```
python3 -m unittest discover -s tests              # a few seconds, no download
python3 tests/random_plants.py                     # 25,000 random pairs, under a minute
python3 tests/shut_in_plants.py 60000              # piping that can be shut in, under a minute
python3 tests/open100.py <graphml folder>          # data: https://zenodo.org/records/14803338
python3 tests/dexpi_check.py --ref reference_pid.xml   # also the DEXPI 2.0.1 reference file, not shipped here
python3 examples/make_example.py                   # writes the example drawings and graphs again
python3 tests/score_cases.py answers.json          # score a returned engineer test
```
A bug report is most useful as two short pipe runs, the way [`tests/test_findings.py`](tests/test_findings.py) writes them: `V-1 > HV-1 > PSV-1 > FLARE`.

## MOC review pack (paid, USD 29)
pid-rev is free and stays complete without it. The pack is for people who want the review sheet for a management of change (MOC) meeting ready-made. It holds a one-file version of this comparison and a second script that turns its result into the sheet:

- one row per finding, with a question for the reviewer and empty cells for answer, action, owner, due date, reviewer and date
- a CSV that opens in Excel, and a page to print
- when a later revision arrives, earlier answers are carried over only to findings that are word for word the same, marked "Confirm again"

It reads the same files and has the same limits as above. The sheet script reads the result of the comparison in the pack, not the `--json` file of `pid_rev`. There are no marked drawing pages in the pack. It does not fill in answers or approvals.

You get a ZIP file. The comparison in it stays under Apache-2.0. The sheet script has a commercial license for one user and may not be passed on; the sheets you make with it are yours. Payment is by PayPal. To buy it or to ask a question first, [open an issue](https://github.com/phamducphuongnam/pid-rev/issues/new) with the title "MOC review pack", and I reply there with the next step. Issues are public: please do not post drawings, plant names, email addresses or payment details.

## License
Copyright 2026 Phạm Đức Phương Nam. Licensed under the [Apache License, Version 2.0](LICENSE); see also [NOTICE](NOTICE).

- You can use it, change it and build it into your own product, also a commercial one. Keep the license and the notice.
- **The reports are yours.** A report or result file that pid-rev writes, including the page code in it, may be used, changed and passed on without any condition.
- It comes without warranty: see sections 7 and 8 of the license.

pid-rev was built with AI coding assistants under the direction of its author. The example drawings are simulated and made for this project. It is a personal project, not a product or service of the author's employer.

If you use it in published work, please cite it: [CITATION.cff](CITATION.cff).

DEXPI and PID-to-Knowledge-Graph are the work of others. pid-rev reads their files and is not affiliated with or endorsed by them.

Report a wrong result: [CONTRIBUTING.md](CONTRIBUTING.md). Report a security problem: [SECURITY.md](SECURITY.md).
