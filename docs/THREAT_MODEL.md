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
- A change that edits `moneypath.yaml` to excuse itself (limits and payouts from the old version still count)

## What the scan cannot catch

- **An approval for a different payout.** It sees that the check runs, not what it is asked about (H005).
- **An approval store that approves by itself.** It trusts the stored data (H008).
- **Payout code that the policy does not name** (H009).
- **A second amount field.** It checks that an amount is limited, not that the same field is sent (H015).
- Guards removed from the `guards` list are reported, but a function wrongly named in the list in *both* versions is only judged by its code.
- Weak secrets, stolen keys, broken logins, SQL injection, or flaws in libraries.
- Anything outside the files: cloud consoles, manual changes, real network state, a proxy's own config.
- Web frameworks other than FastAPI, and languages other than Python. Services it cannot read give UNKNOWN when they are open to the internet.
- Payouts started by schedules, queues or people inside the network. Routes start at the internet.
- An author who writes code to confuse the reader on purpose. Dynamic calls usually give UNKNOWN, but no static reader catches every trick. Keep human review.

Codes like H005 are benchmark cases. A SAFE answer means "no unsafe route was found in what MoneyPath can read". It is not a guarantee.

## Where it is wrong the other way

It can block safe code: login checks in middleware (D054), checks inside decorators (H021), and lookups that refuse through `except KeyError` (H026).

## What the payout brake can and cannot do

It pauses large amounts, new recipients, sudden speed and unusual totals. A patient thief who stays under every limit gets through, up to the daily total. The numbers are fixed and public in this demo. Reviewer names are typed in, not proven, so a real system must connect it to real logins.

## The tool's own safety

- The scanner never runs the code it reads. YAML uses the safe loader. Links outside the folder are refused.
- Secret values are compared by hash and never printed. Secrets written into other text, such as a comment on a changed line, can appear in a suggested patch.
- The GitHub check uses the base branch's tool, a read-only token and no secrets.
- The web API listens on 127.0.0.1, checks the host name, and only offers fixed demo changes. It has no login and is not meant for a network.
