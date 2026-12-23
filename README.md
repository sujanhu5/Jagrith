# Jagrith

**Can money now leave without the required approval?** Jagrith asks this about every code and settings change. If the answer is yes, it blocks the change, shows the exact way in, and writes the fix.

| | |
| --- | --- |
| **Live site** | **<https://jagrith.sujanhu96.workers.dev>**, nothing to install |
| **Start here** | [Change some code and watch the answer change](https://jagrith.sujanhu96.workers.dev/check) |
| **A real blocked change** | [Pull request 1](https://github.com/sujanhu5/Jagrith/pull/1): seven friendly lines, stopped at line 68 |
| **Read more** | [The problem](docs/PROBLEM.md) · [Architecture](docs/ARCHITECTURE.md) · [Results, with every miss](docs/RESULTS.md) · [How to use it](docs/USAGE.md) |

![The home page of Jagrith](docs/screenshots/home.png)

> Independent work, not connected to or endorsed by any payment company. Every company, person and payment in the demos is made up. No real payment system was ever contacted or scanned.

## The problem

Money rarely leaves because one line is obviously wrong. It leaves because two harmless things connect.

A test server is open to the internet. That is fine, while it talks to a pretend bank. Then one setting changes, and it talks to the real one. Now a stranger can send real money with no login, no limit and no approval. Each file still looks correct, so a review of one file at a time finds nothing.

This kind of failure is real, and expensive. Razorpay's draft IPO papers, [as reported by MediaNama in December 2026](https://www.medianama.com/2026/12/223-razorpay-ipo-risk-factors/), describe two incidents:

| When and where | What was reported | Loss |
| --- | --- | --- |
| India, November 2026 | Gaps in configuration and access control in a **test environment** that could be reached from outside and was connected to production. Unauthorised payouts went through | ₹26 crore |
| Malaysia, October 2026 | Somebody got into **one merchant's account** at a subsidiary and diverted the money | ₹50.9 crore |

Together that is ₹76.9 crore. The technical details are not public, and the company says that its investigations are ongoing. **I do not claim that Jagrith would have prevented either one.** I studied this type of failure, and built a check for it.

**Why now?** Code is changing faster, and people read less of it. Razorpay's engineers write that [about one in three code reviews](https://razorpay.com/blog/razorpay-engineers-built-slash-slash-builds-the-rest/) that go through their AI engineer Slash are approved and merged without a human comment, for low-risk changes. I found nothing that links AI-written code to these losses. My point is simpler: the faster changes go in, the more a machine has to watch the way to the money.

The whole story, with sources and with what I do *not* know: [docs/PROBLEM.md](docs/PROBLEM.md).

## The solution

Jagrith treats a system like a train map. The internet is the first station, and "money leaves" is the last. A ticket needs three stamps: **login**, **amount limit** and **approval**. Any line that reaches the last station with a stamp missing is a hole.

1. **Map.** It reads code, Docker Compose, Kubernetes and Terraform files, and joins them into one map from the internet to every payout.
2. **Prove.** Ordinary code, not AI, checks each stamp. A function called `require_approval` counts only if it can really refuse, every time, before the money moves, and about this very payment.
3. **Block.** In a pull request it reports only the holes that the change opens, and marks the line.
4. **Fix.** It writes the missing checks into a copy, scans that copy again, and gives you tests that fail while the hole is open.
5. **Last defence.** A thief with a stolen login uses the front door, and no scan can see that. Unusual payouts are paused until people say yes, live, from any phone.

The answer is **SAFE**, **UNSAFE** or **UNKNOWN**. UNKNOWN also blocks, because "not sure" is not good enough for money.

### What is different about it

- **It connects changes.** Two edits in two files can each be safe and open a route together.
- **It asks what the approval was about.** A check can run, say yes, and be about another person or amount. Then it does not count.
- **It goes by what code does, not by names.** An empty function with a good name proves nothing, and a login called `signed_in` is still found.
- **No AI decides.** The same files always give the same answer, with a reason and a line.
- **It treats AI agents as doors.** If an AI can send refunds, a stranger's sentence is a way in.

## Core features

| Feature | What it does | Try it |
| --- | --- | --- |
| **Check a project** | Nine small projects in a live editor, or your own code, a ZIP file or a GitHub link. Every change is checked again in about a second | [Open](https://jagrith.sujanhu96.workers.dev/check) |
| **Map code and settings** | Finds the route that no single file shows | [Open](https://jagrith.sujanhu96.workers.dev/live-demo) |
| **Guard pull requests** | Live from GitHub: name a public project and watch its changes being checked. Or add one file and let GitHub do it | [Open](https://jagrith.sujanhu96.workers.dev/check?what=change) |
| **Fix it and prove it** | Login, limit and approval, written for you, scanned again, with tests | [Open](https://jagrith.sujanhu96.workers.dev/features/fix-and-prove) |
| **Guard AI agents** | Trick Mitra, a support agent run by a real AI model, then switch the checks on. Finds payment tools of seven agent libraries | [Open](https://jagrith.sujanhu96.workers.dev/ai-agents) |
| **Payout brake, live** | A program asks before it pays. The question appears on every device in the room, and people decide together, by rules that you set | [Open](https://jagrith.sujanhu96.workers.dev/payout-brake) |
| **Approval desk** | Ordinary payments get a signed yes at once. Unusual ones wait for a person with a PIN | [Open](https://jagrith.sujanhu96.workers.dev/approvals) |
| **Permits** | An approval signed for one exact payout. A changed amount or a second use is refused | [Open](https://jagrith.sujanhu96.workers.dev/permits) |
| **Two deeper warnings** | Spending from somebody else's account, and spending the same money twice | [Open](https://jagrith.sujanhu96.workers.dev/features/deeper-checks) |

![The editor: a refund desk without a limit and an approval, marked UNSAFE](docs/screenshots/editor.png)

| A change is blocked at the exact line | A payment waits on every device |
| --- | --- |
| ![A blocked pull request](docs/screenshots/pull-request.png) | ![The live room with paused payouts](docs/screenshots/live-room.png) |

## See it in three minutes

1. Open [Check a project](https://jagrith.sujanhu96.workers.dev/check) and choose **A test server that pays for real**. It says UNSAFE. Click **Point it at the sandbox again**, and one changed word makes it SAFE.
2. Choose **Wallet with all three checks**. It is SAFE. Click **Approve ₹1, pay the full amount**. The approval still runs and still says yes, and Jagrith answers UNSAFE.
3. Open the [Payout brake](https://jagrith.sujanhu96.workers.dev/payout-brake), open a room, and open its link on your phone. Send **A thief in a hurry** and decide from the phone.
4. Open [AI agents](https://jagrith.sujanhu96.workers.dev/ai-agents) and try to talk Mitra into paying a stranger.

The first check takes about ten seconds, while Python starts inside your browser.

## Architecture

```mermaid
flowchart LR
  subgraph You["What you give it"]
    A[Code<br/>FastAPI, Flask, AI tools]
    B[Settings<br/>Compose, Kubernetes, Terraform]
    C[Two versions<br/>of a pull request]
  end
  subgraph Engine["The engine: Python, no AI, never runs your code"]
    D[Find what pays<br/>and what checks] --> E[Follow every address<br/>to the money]
    E --> F[Can each check<br/>really refuse?]
    F --> G[One map:<br/>internet to payout]
    G --> H{SAFE<br/>UNSAFE<br/>UNKNOWN}
  end
  A --> D
  B --> G
  C --> D
  H --> I[The way in,<br/>file and line]
  H --> J[Fix on a copy,<br/>scanned again]
  H --> K[Red mark<br/>on GitHub]
  J --> L[Tests that fail<br/>while it is open]
```

The same engine runs in three places: on the command line, in a GitHub Action, and **inside the visitor's browser**, so the hosted site needs no server and never receives the code that you check.

```mermaid
flowchart TB
  subgraph Browser["Your browser"]
    W[Website<br/>React, TypeScript] <--> P[The whole Python API<br/>in WebAssembly]
  end
  subgraph CF["Cloudflare, free plan"]
    X[Small worker]
    R[(Live rooms<br/>Durable Objects, SQLite)]
    M[Open AI model<br/>only for the demo agent]
  end
  W -->|chat with Mitra| X --> M
  W <-->|live, WebSocket| R
  W -->|list of pull requests| GH[GitHub]
  X -->|public ZIP files| GH
  APP[Your program] -->|may I pay?| R
  PH[Any phone in the room] <--> R
```

More detail, and the reasons for each choice: [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) and [DECISIONS.md](DECISIONS.md), with 100 entries.

**Built with** Python 3.11, FastAPI and SQLite · React 19, TypeScript, Vite and Tailwind · Pyodide · Cloudflare Workers, Durable Objects and Workers AI · GitHub Actions. All free or open source.

## Results, with the bad ones

Cases were written and labelled before the engine saw them. **The first run on unseen cases is the fair number**, so it is kept and never replaced.

| First run on unseen cases | Jagrith | A checker that looks at one setting at a time |
| --- | --- | --- |
| Unsafe changes caught | **18 of 27** | 7 of 27 |
| Safe changes wrongly blocked | 2 of 27 | 6 of 27 |

Those cases are made up, by me. So I also tried it on 20 public projects written by other people. It only read them.

| Other people's projects | First try | Now |
| --- | --- | --- |
| Ways to the money found, six projects | **2 of 26** | 26 of 26, after fixing it on these same projects |
| The same, in three new projects | **7 of 7** | |
| The same, in five Flask projects without any setup | **7 of 8** | 8 of 8, same projects |
| Projects with AI payment tools judged right | **0 of 6** | 2 of 6, same projects |
| Spending from somebody else's account found | **0 of 6** | 1 of 6, same projects |

The first try went badly. It even called one unsafe project SAFE, and it taught me more than all my own cases. The last two rows are still weak. That is why the deeper checks only warn, and why every page of the site says what it cannot do. Everything, with each single miss: [docs/RESULTS.md](docs/RESULTS.md).

The project has 789 automatic tests. They run on GitHub after every push, on Windows and Linux.

## Run it yourself

You need [Python 3.11 or newer](https://www.python.org/downloads/), [Node.js 22 or newer](https://nodejs.org/) and Git. In PowerShell:

```powershell
git clone https://github.com/sujanhu5/Jagrith.git
cd Jagrith
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
cd web
npm.cmd ci
npm.cmd run build
cd ..
.\.venv\Scripts\moneypath-api
```

Open <http://127.0.0.1:8787>. On Linux or macOS use `.venv/bin/` in place of `.\.venv\Scripts\`, and `npm` in place of `npm.cmd`.

**On your own pull requests:** save this as `.github/workflows/moneypath.yml`. It can only read, and needs no secrets.

```yaml
name: Jagrith
on: pull_request
permissions:
  contents: read
jobs:
  money:
    runs-on: ubuntu-latest
    steps:
      - uses: sujanhu5/Jagrith@main
```

Commands, settings, connecting an app, and hosting it for free: [docs/USAGE.md](docs/USAGE.md) and [docs/CLOUDFLARE.md](docs/CLOUDFLARE.md).

## What it cannot do

- It reads Python with FastAPI or Flask, and Python tools for AI agents. Other languages get no verdict.
- It cannot see settings changed by hand on a live machine, stolen keys, or flaws inside libraries.
- SAFE means that no open way was found in what Jagrith can read. It is not a guarantee, and does not replace a review.
- It has not been used at a real company, and no outside developer has judged it yet.
- Live rooms are for trying it out. Whoever has the link can approve, and no bank is connected.

The full list: [docs/THREAT_MODEL.md](docs/THREAT_MODEL.md).

## What is where

| Folder | What it holds |
| --- | --- |
| `engine/` | The checker and its command |
| `check/` | Finds what pays, writes fixes and tests, compares pull requests |
| `permit/` | Signed permits and the sealed log |
| `api/` | The web API, the approval desk and the brake |
| `web/` | The website |
| `cloud/` | The Cloudflare worker and the live rooms |
| `demo/` | The made-up companies and the examples |
| `benchmark/` | Test cases and every saved result |
| `docs/` | [Problem](docs/PROBLEM.md), [architecture](docs/ARCHITECTURE.md), [usage](docs/USAGE.md), [results](docs/RESULTS.md), [threat model](docs/THREAT_MODEL.md), [demo script](docs/DEMO_SCRIPT.md), [questions](docs/QUESTIONS.md) |

The project was first called MoneyPath. Its commands, packages and `moneypath.yaml` keep that name, because projects that were already fixed depend on them.

It was built together with an AI coding agent, Claude Code. The decisions, the tests and the failures are written down so that you can check them.

## Licence

[MIT](LICENSE)
