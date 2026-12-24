# Security

## Report a problem
Do not open a public issue. Use **Security > Report a vulnerability** on the GitHub page of this repository.

Say which file triggers the problem and what happens. Please do not send drawings of a real plant: a small invented file is enough.

One person maintains this project, so there is no guaranteed response time. Only the latest version gets fixes.

## What counts
- an input file (`graph.json`, DEXPI or Proteus XML) that runs code, reads other files, or puts active content into the report
- a report that loads something from outside

pid-rev makes no network connection and runs on your computer.

**A wrong or missing finding is not a security problem, but it can be a safety one.** Report it as an issue: see [CONTRIBUTING.md](CONTRIBUTING.md).
