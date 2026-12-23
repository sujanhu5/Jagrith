# Results

What was measured, how, and what went wrong. The same numbers are on the [site](https://jagrith.sujanhu96.workers.dev/results), and the files behind them are in [benchmark/results](../benchmark/results).

**Read the first runs.** They show how Jagrith does on something new. Later numbers on the same cases flatter it, because it was improved with them.

## Made-up changes

124 made-up changes, half safe and half unsafe. Labels and reasons were committed before the engine was run on them.

| First run on unseen cases | Jagrith | Simple checker |
| --- | --- | --- |
| **Version 2**, Kubernetes: unsafe changes caught | **8 of 12** | 4 of 12 |
| Version 2: safe changes wrongly blocked | 0 of 12 | 2 of 12 |
| **Version 1**, Compose and Terraform: unsafe changes caught | **10 of 15** | 3 of 15 |
| Version 1: safe changes wrongly blocked | 2 of 15 | 4 of 15 |

**Trust the first runs.** Three of the four version 2 misses came from one bug with copied Kubernetes secrets. It is fixed, and today the same cases give 11 of 12, but that is no longer a clean test. The development cases (35 of 35 caught, 1 of 35 wrongly blocked) flatter the engine, because it was improved on them.

**All cases are synthetic and written by the same builder as the engine.** They do not predict results on real code. Every mistake is listed in [benchmark/results/RESULTS.md](../benchmark/results/RESULTS.md) and on the Results page.

## On other people's code

Jagrith then read public projects from GitHub that move money. It never ran them. A "way to the money" is a web address open to the internet that can reach a payout function.

| | First try, 6 projects | After fixes, same 6 | 3 new projects, first try |
| --- | --- | --- | --- |
| Ways to the money found | **2 of 26** | 26 of 26 | **7 of 7** |
| Login read correctly, of those found | 1 of 2 | 24 of 26 | 6 of 7 |
| Unsafe projects called SAFE | 1 | 0 | 0 |

**The first try went badly**, and showed what made-up cases had hidden: handlers that move money themselves, logins in type aliases, routers added in loops, injected services. The middle column flatters the engine, because it was fixed using those projects. The last column is the fair one, but it is small. Expected answers were sealed in Git by fingerprint before each first scan. Most of the projects are small learning projects, so this is not proof for a real company's system.

![The first try beside the later one](screenshots/outside-code.png)

**Flask, with no setup.** For five more projects, built with Flask, Jagrith also had to find the money functions by itself. The first try found **7 of 8** ways to the money and called no unsafe project safe, but flagged 8 addresses too many. The miss was a project in Spanish. After fixing the causes it finds all 8 in these same projects, which is no longer a fair test.

**Two harder questions.** A login, a limit and an approval do not say whose money is spent, or whether it can be spent twice. Jagrith now looks for both, and was tried on all fourteen projects:

| Mistake | First try | After fixes, same projects |
| --- | --- | --- |
| A logged-in person can spend from somebody else's account | **0 of 6** | 1 of 6 |
| Two requests at once can spend the same money | **4 of 18** | 11 of 18 |
| False alarms | 1 | 0 |

It still misses most cases of the first kind, mainly calls that pass through several services. So these findings **warn and never block**, and an empty list proves nothing.

**Tools of AI agents.** Tried on six more projects that let an AI handle refunds or transfers:

| | First try | After fixes, same projects |
| --- | --- | --- |
| Projects given the right answer | **0 of 6** | 2 of 6 |
| Unsafe projects called SAFE | **0** | 0 |
| AI tools that pay, found | **3 of 7** | 6 of 7 |
| Their checks: read right, not proven, read wrong | **0, 0, 6** | 2, 6, 0 |
| Harmless tools flagged | 0 | 3 |

Three of these projects hold large refunds back for a person, through policy code that Jagrith cannot prove. At first it said "no checks". Now it says "not proven", which still stops a change. One project hands over 69 tools from a table. Jagrith can follow that now. It finds two of the three that pay, and flags two harmless ones.

The built-in approvals have a test set of their own, `benchmark/tools.py`: 44 small programs, more than half of them traps. The answers were written before the engine knew any of these approvals. It called 7 of the 30 unsafe ones safe before, and none now, and all 20 held-out cases were right on the first run. **The same builder wrote these cases, just before writing the rules**, so real projects will do worse. None of the six outside projects uses such an approval.

Project names are left out, because it would be unfair to list strangers' weak spots in public.

## Make the numbers again

```powershell
.\.venv\Scripts\python benchmark/run.py
.\.venv\Scripts\python benchmark/tools.py --split heldout
```

The tests on other people's projects cannot be repeated from this repository alone, because those projects are not part of it. How they were done is in [benchmark/README.md](../benchmark/README.md).
