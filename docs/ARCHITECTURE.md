# Architecture

## The whole picture

One engine, written once in Python, runs in three places:

| Where | How it is started | What it is for |
| --- | --- | --- |
| Command line and local website | `moneypath`, `moneypath-review`, `moneypath-api` | Your own projects, on your own computer |
| GitHub Action | `uses: sujanhu5/Jagrith@main` | Every pull request |
| The visitor's browser | Python in WebAssembly, in a background thread | The hosted site. No server, and the code that you check is not sent anywhere |

```mermaid
flowchart TB
  subgraph Core["Python, the same everywhere"]
    ENG[engine<br/>map, prove, compare]
    CHK[check<br/>find what pays, fix, tests, pull requests]
    PER[permit<br/>signed approvals, sealed log]
    APIX[api<br/>web API, approval desk, brake]
    CHK --> ENG
    APIX --> CHK
    APIX --> PER
  end
  CLI[Command line] --> CHK
  ACT[GitHub Action] --> CHK
  LOC[Local website] --> APIX
  HOS[Hosted website,<br/>inside the browser] --> APIX
  HOS --> WRK[Cloudflare worker]
  WRK --> ROOM[(Live rooms)]
  WRK --> AI[AI model for the demo agent]
  WRK --> ZIP[Public ZIP files from GitHub]
```

Three rules hold everywhere:

1. **The code that is checked is never run.** It is parsed into a tree and read.
2. **No AI takes part in the answer.** The AI on the site is the *patient*: a support agent that you can trick.
3. **Not sure means no.** What cannot be read gives UNKNOWN, and UNKNOWN blocks.

## From files to an answer

```mermaid
flowchart LR
  subgraph Files
    KU[Kubernetes]
    C[Docker Compose]
    T[Terraform subset]
    P[moneypath.yaml]
    S[FastAPI or Flask source]
  end
  C --> SV[Services, settings, networks]
  KU --> SV
  T --> SV
  S --> F[Flow: follow each endpoint]
  P --> G[Guard reader: can it refuse?]
  S --> G
  G --> F
  F --> BI[Binding: is the approval about what is paid?]
  BI --> B
  SV --> B[Graph builder]
  F --> B
  B --> R[Search over place + guards]
  R --> V{SAFE / UNSAFE / UNKNOWN}
  V --> E[Explanation templates]
  V --> X[Fix on a temporary copy, scan again]
  E --> CLI[Command line]
  E --> API[FastAPI API]
  E --> GH[GitHub job summary]
  X --> CLI
  X --> API
  API --> W[React website]
  K[Payout brake + SQLite] --> API
```

## Engine (`engine/moneypath/`)

| File | Job |
| --- | --- |
| `project.py` | Reads files. Refuses links that lead outside the project and files over 1 MB. |
| `yamlload.py` | Safe YAML loading that remembers line numbers. |
| `kubernetes.py`, `compose.py`, `terraform.py` | Turn config into services: settings, networks, open ports. |
| `policy.py` | Reads `moneypath.yaml`. `strictest()` stops a change from loosening its own rules. |
| `pycode.py` | Reads Python with `ast` and works out constants and settings. Never runs the code. |
| `guards.py` | Decides whether a function really is a guard. |
| `binding.py` | Compares what a guard was asked about with what is paid. |
| `flow.py`, `flask.py` | Finds endpoints and follows each one to payouts and outgoing calls. |
| `agents.py`, `holds.py` | Finds the tools of AI agents, and checks who really says yes to a built-in approval. |
| `builder.py` | Joins everything into one graph. |
| `search.py` | Finds routes, and which of them a change created. |
| `scan.py` | `scan` and `diff`. |
| `explain.py`, `report.py`, `fix.py`, `ai.py`, `cli.py` | Words, output formats, fixes, optional AI wording, commands. |

### The graph

Nodes are the internet, services, credentials, endpoints and payout actions. Edges mean "can reach" or "can use". Every edge has a file and line. An edge out of an endpoint also carries the guards that have definitely run before it. Credentials are drawn as nodes, but the search treats them as keys: an edge that needs a key can only be used by a caller that holds it.

### Confirming a guard

For each test in a guard function, the reader asks what is proven if the test is true, and if it is false. `if token != SECRET: raise` proves the login on the line after it. A guard is confirmed only if **every** normal way out of the function comes after such proof. The proof has to compare something from the request with something the caller does not control. That is why these do not count:

- a function that only logs, always passes, or checks that a header is present
- a refusal swallowed by `except` or `suppress()`
- a debug header that skips the check
- a check called without `await`, after the payout, or on only one branch
- an amount limit above `max_amount_paise`
- a guard replaced through `dependency_overrides` or by assigning to the module

If the source is not in the project or a setting is decided elsewhere, the guard is UNKNOWN.

### Approval binding

Each value gets a name that says where in the request it came from, such as `body.recipient`. Names survive assignments, helper calls, `model_dump()` and dictionaries. The names given to a guard are compared with the names that are paid:

- **tied**: equal, so the approval is about this payout
- **mismatched**: both known and different, so the guard is withdrawn and the route is UNSAFE
- **loose**: Jagrith cannot tell. The route passes with a "weak approval" warning, or fails with `--strict-approvals`

### The search

The state is (place, confirmed guards, unconfirmed guards, certain or not, first endpoint, caller, used something new). A plain search over places would let a guarded route hide an unguarded one that meets it later. The number of states is finite, so cycles end. Breadth-first order finds the shortest route, and sorted edges make the output identical every time.

For `diff`, an edge is new if the older version had no such edge with equal or weaker protection. A route is new if it needs a new edge or a newly held key.

### What it can read

- **Kubernetes**: Deployment, StatefulSet, DaemonSet, Pod, Service, Ingress, NetworkPolicy (incoming rules), ConfigMap, Secret names, Namespace. The same secret name and key in two namespaces counts as the same credential. Helm, Kustomize patches, Gateway API and service meshes give UNKNOWN.
- **Compose**: `build`, `image`, `environment`, `env_file`, `.env`, `ports`, `networks`, `secrets`, override file, YAML anchors, Dockerfile `ENV`. `include` and `extends` give UNKNOWN.
- **Terraform**: `variable`, `locals`, `terraform.tfvars`, `aws_instance` (a `Service` tag gives the name), `aws_lambda_function`, `aws_lambda_function_url`, `aws_security_group`, `aws_security_group_rule`, `aws_vpc_security_group_ingress_rule`. Modules, load balancers and API gateways give UNKNOWN. Other resource types are listed as a note.
- **Python**: FastAPI apps, routers, prefixes, dependencies, helpers, classes, `httpx`, `requests`, `aiohttp`.
- **AI tools**: MCP servers, OpenAI Agents, LangChain and LangGraph, Pydantic AI, Google ADK, Agno, CrewAI. A tool is an entry like a web address, and the route starts with text that a stranger wrote.
- **Flask**: apps, factories, blueprints, class views, decorators, `before_request`, session logins. Checks that refuse by answering are rewritten, only for reading, as functions that raise, so the same rules judge both frameworks.

## Finding, fixing, proving (`check/moneypath_check/`)

| File | Job |
| --- | --- |
| `discover.py` | Finds what pays and what checks, without a setup file. It goes by what the code does: takes money off a balance, calls a payment provider, sends an amount and a receiver to another computer, refuses without a session. These are proposals. The engine still has to confirm each check. |
| `workspace.py` | Takes a folder, ZIP, GitHub link or typed code, and keeps a copy to work on. |
| `repair.py`, `guards_file.py`, `tool_guards.py` | Write the missing checks in front of a function, never inside it, and scan again. |
| `proof.py`, `tool_proof.py` | Write tests that attack each address, for you to run. |
| `review.py`, `pulls.py`, `comment.py` | Compare two versions, and say what a change opened. An address counts together with its file, so the same address in another service hides nothing. |
| `risks.py` | The two warnings: somebody else's money, and money spent twice. |

## Permits (`permit/moneypath_permit/`)

A permit is a payout (id, recipient, amount, who asked, expiry) signed by approvers with Ed25519 keys. `require_permit()` goes right before the money leaves. It checks signatures first, then expiry, then every field, then that approver and requester differ, then that large amounts have two approvers, and last it marks the payout as used in SQLite. The payout service holds public keys only. The scanner knows this function and counts it as a tied approval. `AuditLog` links each line to the one before with a hash, so a quiet edit shows up.

The PayNest demo companies use ordinary approvals. Permits are shown on their own page.

## API and payout brake (`api/moneypath_api/`)

`demo.py` applies one or more of a fixed list of changes to a temporary copy of PayNest and runs the real engine. It never accepts a path. `brake.py` keeps payouts in SQLite as whole paise. Each request takes the write lock before it reads anything (`BEGIN IMMEDIATE`), so requests at the same moment are judged one after another. A unique (account, idempotency key) pair stops double payouts.

## Website (`web/`)

React, TypeScript, Vite, Tailwind CSS, Framer Motion and React Flow. Every number comes from the API, which reads `benchmark/results/results.json`. The home page picture is drawn from a real scan. The editor on the check page sends the text to the engine after each change, and shows only the answer to the newest text.

## The hosted site (`cloud/`, `web/src/hosted/`)

The build packs the Python files into one file whose name holds its fingerprint, so that a new page never meets an old program. In the browser a background thread starts Python and answers the same requests that the local API would. Answers that never change come ready-made with the site.

`worker.js` does only what a browser cannot: ask the AI model, pass on public ZIP files, and lead to the live rooms. It takes requests only from the site itself, and limits each visitor.

**Live rooms** (`room.js`). Each room is an object of its own with a small SQLite database, and handles one message at a time, so two requests in the same moment cannot slip past the totals together. Programs ask with one web request and a key that can never approve. People answer over a WebSocket, and every screen gets the new state. The rules are a second copy of `brake.py`, in JavaScript. A test plays 220 recorded steps through both and compares every answer. A room deletes itself after three quiet days.

## GitHub check (`.github/workflows/moneypath.yml`)

Installs Jagrith from the base branch, compares base with the merged change, and writes the route to the job summary. The pull request's code is read as text and never run.
