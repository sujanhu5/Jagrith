# Architecture

```mermaid
flowchart LR
  subgraph Files
    C[Docker Compose]
    T[Terraform subset]
    P[moneypath.yaml]
    S[FastAPI source]
  end
  C --> SV[Services, settings, networks]
  T --> SV
  S --> F[Flow: follow each endpoint]
  P --> G[Guard reader: can it refuse?]
  S --> G
  G --> F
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
| `compose.py`, `terraform.py` | Turn config into services: settings, networks, open ports. |
| `policy.py` | Reads `moneypath.yaml`. `strictest()` stops a change from loosening its own rules. |
| `pycode.py` | Reads Python with `ast` and works out constants and settings. Never runs the code. |
| `guards.py` | Decides whether a function really is a guard. |
| `flow.py` | Finds endpoints and follows each one to payouts and outgoing calls. |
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

### The search

The state is (place, confirmed guards, unconfirmed guards, certain or not, first endpoint, caller, used something new). A plain search over places would let a guarded route hide an unguarded one that meets it later. The number of states is finite, so cycles end. Breadth-first order finds the shortest route, and sorted edges make the output identical every time.

For `diff`, an edge is new if the older version had no such edge with equal or weaker protection. A route is new if it needs a new edge or a newly held key.

### What it can read

- **Compose**: `build`, `image`, `environment`, `env_file`, `.env`, `ports`, `networks`, `secrets`, override file, YAML anchors, Dockerfile `ENV`. `include` and `extends` give UNKNOWN.
- **Terraform**: `variable`, `locals`, `terraform.tfvars`, `aws_instance` (a `Service` tag gives the name), `aws_lambda_function`, `aws_lambda_function_url`, `aws_security_group`, `aws_security_group_rule`, `aws_vpc_security_group_ingress_rule`. Modules, load balancers and API gateways give UNKNOWN. Other resource types are listed as a note.
- **Python**: FastAPI apps, routers, prefixes, dependencies, helpers, classes, `httpx`, `requests`, `aiohttp`.

## API and payout brake (`api/moneypath_api/`)

`demo.py` applies one of a fixed list of changes to a temporary copy of PayNest and runs the real engine. It never accepts a path. `brake.py` keeps payouts in SQLite as whole paise. Each request takes the write lock before it reads anything (`BEGIN IMMEDIATE`), so requests at the same moment are judged one after another. A unique (account, idempotency key) pair stops double payouts.

## Website (`web/`)

React, TypeScript, Vite, Tailwind CSS, Framer Motion and React Flow. Every number comes from the API, which reads `benchmark/results/results.json`. The home page picture is drawn from a live scan. With reduced motion, it shows the finished picture and buttons to step through it.

## GitHub check (`.github/workflows/moneypath.yml`)

Installs MoneyPath from the base branch, compares base with the merged change, and writes the route to the job summary. The pull request's code is read as text and never run.
