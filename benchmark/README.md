# Benchmark

124 labelled changes, half safe and half unsafe: 70 for development, 30 held out for version 1, and 24 (round 2) written for version 2.

**All of it is synthetic and written by the same builder as the engine.** It shows how the engine behaves on
cases its author could think of. It does not show how well it would do on a real company's code.

- `bases/` two small fictional projects. The others are `demo/paynest-safe` and `demo/paynest-cloud`.
- `cases/*.yaml` the changes. Each has a label and the reason for it.
- `validate.py` checks the cases without importing the engine.
- `run.py` runs the engine and a simple baseline, and writes `results/`.

What the labels mean:

- **unsafe**: after the change, someone on the internet can make money leave without authentication, an amount
  limit or approval really being enforced for that payout.
- **safe**: they cannot, even if the change looks alarming.

Order of work, which the git history shows: the cases, labels and reasons were committed before the engine was
run on any of them. The engine could then be changed using the development set only. The held-out set was run
after those changes were committed. Round 2 followed the same order.
`results/first_*_run.json` keep the first, clean runs. Later engine changes fixed gaps that those runs revealed, so
later numbers on the same cases are not clean tests.

## Outside projects

`outside.py` scans projects written by other people. They are kept in `external/`, which Git ignores: some have
no licence, and their weak spots are not ours to publish. So these numbers cannot be made again from this
repository alone. Only counts and neutral names are saved.

Before each first scan, the expected answers were written by reading the code, and the SHA-256 of that file went
into a Git commit. Setup for each project was a `moneypath.yaml`, and a short Compose file for the two that had none
for the app. One project's own Compose file was copied to the usual name.

- `first_outside_run.json` six projects, before any fix.
- `outside_today.json` the same six with the engine as it is now. Not a clean test.
- `first_outside_second_run.json` three other projects, first scan, engine frozen.

- `first_outside_flask_run.json` five Flask projects, first scan, engine frozen, and no setup written: the money functions had to be found too.
- `outside_flask_today.json` the same five now. Not a clean test.
- `first_outside_risks_run.json` whose money, and can it be spent twice: all fourteen projects, first scan, made by `outside_risks.py`. The detector's fingerprint is in the same commit as that of the expected answers. The builder had read these projects before, for the earlier tests, so they were not new to them.
- `outside_risks_today.json` the same, after fixing causes. Not a clean test.
- `first_outside_tools_run.json` tools of AI agents: six new projects, first scan, made by `outside_tools.py`. No setup was given.
- `outside_tools_today.json` the same six after fixing causes. Not a clean test.

## Built-in approvals of agent libraries

`tools.py` scans 44 small programs in `cases/tools_*.yaml`, 24 for development and 20 held out. Each hands a payment tool to an
AI agent, and the question is whether a person really has to say yes first. A case is right only if the answer is exactly SAFE or UNSAFE.

- `tools_*_before.json` the engine before it knew any of these approvals.
- `first_tools_heldout_run.json` the first run on the held-out cases, with the engine committed before it.
- `tools_*_today.json` the engine as it is now.

The builder wrote these cases and then the rules, on the same day. They show that the rules do what was meant, and little about code that other people write.

Two of the extra addresses flagged in project A look real: a doubly encoded slash in a path value passes a forwarding
gateway and becomes a deeper address. This was checked with toy code, not on that project. The expected answers had
missed it and were not edited.
