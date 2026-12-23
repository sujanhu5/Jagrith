# Threat model

## What we protect

Money leaving through a payout. The rule: every route from the internet to a payout must pass authentication, an amount limit and approval.

## Who might break it

1. **A tired colleague** who makes a small change with a big effect. This is the main case.
2. **A stranger on the internet** who finds the open route.
3. **A pull request author** who tries to trick the check.
4. **A thief with a stolen login** who uses an approved route. The payout brake is for this one.

## What the scan can catch

- A test or internal service that can now reach live payouts, directly or through other services
- A guard that is missing, switched off by a setting, too late, on one branch only, or fake
- A limit above the policy
- A key shared with a service that should not have it
- A service or port newly open to the internet
- An approval or limit that was asked about a different recipient, amount or payout id than the one sent
- Two changes that are safe alone and unsafe together
- A Kubernetes network policy that is opened, or that no longer matches anything
- A change that edits `moneypath.yaml` to excuse itself (limits and payouts from the old version still count)

## What the scan cannot catch

- **An approval that is loosely linked.** When values pass through a database or an expression such as `note or recipient` (R009), it warns that the link is not proven but passes. Use `--strict-approvals` to fail these.
- **An approval store that approves by itself.** It trusts the stored data (H008).
- **Payout code that the policy does not name** (H009).
- Guards removed from the `guards` list are reported, but a function wrongly named in the list in *both* versions is only judged by its code.
- Weak secrets, stolen keys, broken logins, SQL injection, or flaws in libraries.
- Anything outside the files: cloud consoles, manual changes, real network state, a proxy's own config.
- AI agents: only Python tools are read. Jagrith assumes that the AI reads text from strangers. It does not judge the AI, its instructions or its other tools, and does not know who sits at the keyboard. If the AI talks with customers, the built-in approval of an agent library may ask the customer, and Jagrith would count that yes. A question sent to an MCP client counts as "not proven", because the program on the other side answers it.
- Web frameworks other than FastAPI and Flask, and languages other than Python. Services it cannot read give UNKNOWN when they are open to the internet.
- Payouts started by schedules, queues or people inside the network. Routes start at the internet.
- An author who writes code to confuse the reader on purpose. Dynamic calls usually give UNKNOWN, but no static reader catches every trick. Keep human review.

Codes like H005 are benchmark cases. A SAFE answer means "no unsafe route was found in what Jagrith can read". It is not a guarantee.

## Where it is wrong the other way

It can block safe code: login checks in middleware (D054), a login that returns nobody and is only refused later in the handler, and lookups that refuse through `except KeyError` (H026).

## What the payout brake can and cannot do

It pauses large amounts, new recipients, sudden speed and unusual totals. A patient thief who stays under every limit gets through, up to the daily total. The numbers are fixed and public in this demo. Reviewer names are typed in, not proven, so a real system must connect it to real logins.

## Checking other people's code

The page reads folders and can write to one, so it only answers this computer, and only requests with its own header. ZIP paths that point outside are refused, sizes are limited, links are not followed, and GitHub downloads come from one fixed server. Scanned code is parsed and never run.

The checks it writes are simple on purpose. The login is one shared token, so it proves "somebody trusted", not who. The approval key must not be on the approver's screen of the same person who asks for the payment. Use your own login and approval system where you have one.

## The proof tests

They import and run the project, so only its own people should run them, on a copy or a development computer. Payout functions are replaced, database addresses point to nowhere, and Python connections to other computers are refused. This is care, not a sandbox: code that runs when a file is imported still runs, and a driver written in C could connect by itself if its address is written in the code.

## The approval desk

It answers only on this computer. Pages need the header that other websites cannot send, and apps sign each question with their own key. PINs are stored as slow hashes, and five wrong ones lock the name for a minute.

It does not protect against somebody who controls the computer it runs on, or who has an app's key. It does not know who asked for a payment, so it cannot stop a person from approving their own. The first person to open a new desk sets it up, so do that yourself.

## The pull request check

A pull request is written by somebody else, so nothing in it is trusted. It is read and never run, its names cannot act as Markdown or as commands to GitHub, and the checker comes from outside the pull request.

One limit remains. With `on: pull_request`, GitHub uses the workflow file from the pull request itself, so somebody who can edit that file can switch the check off. Protect `.github/` with required reviews, or make the check required for the whole organisation.

### Live rooms on the hosted site

- The link opens the room, and whoever has it can approve. The names are what people typed. "Two people" means two browsers, and one person can open two.
- The app key can only ask. The secrets are long and random, the room stores only their fingerprints, and the link carries its secret behind the `#`, which is not sent to a server.
- The room's rules are a second copy of the brake's, in JavaScript. A test runs 220 recorded steps through both.
- A room is stored at Cloudflare until three quiet days have passed.

## What permits can and cannot do

They stop a changed amount or name, a second use, forged signatures, self-approval, and large payouts with one approval, even if an unsafe route is open. They do not help if:

- the payout service does not call `require_permit`, or money can leave another way
- an approver's private key is stolen, or an approver signs without reading
- someone can change the payout service's code or its list of public keys

Where real keys are kept (a hardware token or a key service) is up to you. If sending fails after a permit is used, a new approval is needed. The audit log shows edits only if its newest seal is also kept somewhere else.

## The tool's own safety

- The scanner never runs the code it reads. YAML uses the safe loader. Links outside the folder are refused.
- Secret values are compared by hash and never printed. Secrets written into other text, such as a comment on a changed line, can appear in a suggested patch.
- The GitHub check uses the base branch's tool, a read-only token and no secrets.
- The web API listens on 127.0.0.1, checks the host name, and only offers fixed demo changes. It has no login and is not meant for a network.
