# MoneyPath

**MoneyPath checks each code or settings change and asks one question: can money now leave without the required approval?** If yes, it blocks the change and shows the exact route.

![The home page showing an unsafe route from the internet to a payout](docs/screenshots/home.png)

## The problem in simple words

A test server is open to the internet. That is fine, because it only talks to a fake payout service. One day someone changes a single line so that it talks to the real one.

Each setting looks harmless alone. Together they let a stranger send real money, with no login, no amount limit and no approval. A checker that looks at one setting at a time does not see how they connect.

MoneyPath reads the project files, draws a map from the internet to every payout, and follows every route. Each route must pass three checks: **authentication**, an **amount limit** and **approval**.

- **SAFE**: every route has all three, confirmed in the code.
- **UNSAFE**: a route is missing at least one.
- **UNKNOWN**: MoneyPath could not tell. This also fails, because "not sure" is not good enough for money.

A second tool, the **payout brake**, covers what the map cannot: a thief with a stolen login who uses an approved route.

PayNest, MiniPay and CloudPay are fictional. Nothing here touches real money or a real company. This is independent work, not connected to any payment company.

## Set up on Windows

You need [Python 3.11 or newer](https://www.python.org/downloads/), [Node.js 22 or newer](https://nodejs.org/) and Git. Docker is not needed. Run these in PowerShell from the project folder:

```powershell
python -m venv .venv
.\.venv\Scripts\python -m pip install -e ".[dev]"
cd web
npm.cmd ci
npm.cmd run build
cd ..
.\.venv\Scripts\moneypath-api
```

Open <http://127.0.0.1:8787>. Press Ctrl+C to stop.

On Linux or macOS, use `.venv/bin/` instead of `.\.venv\Scripts\` and `npm` instead of `npm.cmd`.

## Commands

Check one project, or compare two versions:

```powershell
.\.venv\Scripts\moneypath scan demo/paynest-safe
.\.venv\Scripts\moneypath diff demo/paynest-safe demo/paynest-unsafe
```

| Option | What it does |
| --- | --- |
| `--format json` or `--format markdown` | Output for other tools. The default is text. |
| `--suggest-fix` | Tries a fix on a temporary copy and scans again before calling it verified. |

Exit codes: `0` safe, `1` unsafe or unknown, `2` the tool could not run.

Run the fake company and the fake attack, on this computer only:

```powershell
.\.venv\Scripts\python demo/run_paynest.py demo/paynest-safe
.\.venv\Scripts\python demo/run_paynest.py demo/paynest-unsafe
```

Run all tests and the benchmark:

```powershell
.\.venv\Scripts\python -m pytest
npm.cmd --prefix web test
.\.venv\Scripts\python benchmark/run.py
```

While changing the website, run `moneypath-api` in one window and `npm.cmd --prefix web run dev` in another, then open <http://127.0.0.1:5173>.

## Use it on your own project

Add a `moneypath.yaml` beside your Compose or Terraform files:

```yaml
version: 1
payouts:
  - function: send_money          # the function that makes money leave
    live_when: { BANK_MODE: live } # optional: only counts with this setting
max_amount_paise: 5000000          # Rs 50,000. Always whole paise.
guards:                            # functions that claim to be checks
  - { function: require_login, type: authentication }
  - { function: check_limit, type: amount_limit }
  - { function: check_approval, type: approval }
  - { function: only_services, type: service_key } # optional: a key between services
```

You can also list `payout_hosts` (outside addresses that move money) and `services: { name: { code: folder } }` when the code folder cannot be read from the Compose file. Naming a guard is only a claim. MoneyPath still has to confirm it in the code. See [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) for what it can read.

## Results

100 made-up changes, 50 safe and 50 unsafe. Labels and reasons were committed before the engine saw any of them.

| | MoneyPath, held-out first run | Simple checker, held-out | MoneyPath, development |
| --- | --- | --- | --- |
| Unsafe changes caught | **10 of 15** | 3 of 15 | 35 of 35 |
| Safe changes wrongly blocked | 2 of 15 | 4 of 15 | 1 of 35 |
| Precision | 83.3% | 42.9% | 97.2% |
| Recall | 66.7% | 20.0% | 100.0% |

**Trust the held-out first run.** The engine was improved using the development cases, so that column flatters it. After the first held-out run, a general audit for hidden payouts improved the engine again (11 of 15 today), but that number is no longer a clean test.

**All cases are synthetic and written by the same builder as the engine.** They do not predict results on real code. Every mistake is listed in [benchmark/results/RESULTS.md](benchmark/results/RESULTS.md) and on the Results page.

| Live demo | Payout brake |
| --- | --- |
| ![A blocked change with its route](docs/screenshots/live-demo.png) | ![Paused payouts with reasons](docs/screenshots/payout-brake.png) |

## Limits

- It reads Docker Compose, a small part of Terraform, and FastAPI. Other web frameworks give UNKNOWN.
- It checks that an approval check runs, not that it asks about the same payout that is sent.
- It only knows the payout functions and hosts named in `moneypath.yaml`.
- Login checks written as middleware or decorators are not confirmed, so safe projects can be blocked.
- It cannot see settings changed by hand on a live machine.
- The demo website has no login. It listens on this computer only. Do not put it on a network.

[docs/THREAT_MODEL.md](docs/THREAT_MODEL.md) has the full list.

## Folders

`engine/` checker and command line tool, `api/` web API and payout brake, `web/` website, `demo/` fake company, `benchmark/` cases and results, `docs/` documents. [DECISIONS.md](DECISIONS.md) says why things are the way they are.
