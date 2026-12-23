# Progress

## Done
- Version 1, saved as tag `v1-demo` and branch `v1-saved`
- Version 2 on branch `v2`: approval binding, Kubernetes, SARIF, strict mode, signed permits, audit log, combined changes in the live demo, permit page, 24 new benchmark cases with the first run kept
- Nine outside projects read: six to learn from, three unseen. Results on the Outside code page

- A page for each of the nine options, with a playing example, its limits and a way to try it
- An editor in Check a project: nine small projects with changes to try, or your own code, checked again after every change
- Logins, limits, approvals and payouts are also recognised by what the code does, not only by their names
- Live on the hosted site: pull requests of any public GitHub project, and rooms where an app asks and people on several devices approve together
- The GitHub check ran for real on 23 December 2026: it failed a risky pull request and marked line 68
- The whole site can be hosted on Cloudflare's free plan: Python runs in the visitor's browser, and a small worker asks an open AI model
- A working support agent to talk to and trick, with a real AI model or a practice agent
- Tools of AI agents as doors to the money: found, fixed, proven, shown in pull requests
- Two deeper checks: spending somebody else's money, and spending the same money twice. In Check my code and in pull requests, as warnings
- Step 4 of 5: Flask, with logins, fixes and proof tests, tried on five outside projects
- Step 3 of 5: tests that prove each hole, before and after a fix
- Step 2 of 5: approval desk that joins the fixes, permits and brake
- Step 1 of 5: pull request check without a setup file, as a GitHub Action, a command and a page
- Check my code: folder, ZIP or GitHub link, automatic finding, fixes with a new scan, apply and undo

## In progress
- Step 5 of 5: let other developers judge it. The guide (docs/TRY_IT.md) and the feedback form are ready, and nobody has answered yet

## Next step
- More outside projects, with expected answers written by someone else

## Known problems
- Online at https://jagrith.sujanhu96.workers.dev since 23 December 2026. In three tries the real AI model, glm-4.7-flash, paid one honest refund and fell for neither of two tricks. That is too few to say how often it can be tricked
- A push to GitHub does not start a new build on Cloudflare yet. `npm run deploy` in the cloud folder does
- The check of AI tools got 0 of 6 outside projects right at first, and 2 of 6 now, with 3 harmless tools flagged. It cannot prove approvals that live in policy code. Its fixes were run with the real MCP package, versions 1 and 2, on the example in demo/ai-agent
- The built-in approvals of agent libraries are known since 23 December 2026, but were tested only on 44 cases written by the same builder. No outside project with such an approval has been tried. The rules come from the libraries' documentation, and the libraries were not run
- Not read: approvals set on a remote MCP server, Microsoft Agent Framework, and toolset wrappers of Pydantic AI
- The two deeper checks miss a lot: calls through several services, refunds tracked by a status, and money sent out before the balance changes (1 of 6 and 11 of 18 found)
- Misses H008, H009, R009 and false blocks H026, D054 (see benchmark/results/RESULTS.md)
- A login that is optional in one place and required in another is read as missing (outside project I)
- Python 3.12 f-strings with nested quotes cannot be read on Python 3.11. Those files are reported, and the answer is not SAFE
- Check my code reads FastAPI and Flask. Other frameworks and languages get no verdict
- An amount that is not in the request, such as a refund by order number, cannot be limited automatically
- Very large projects are slow. One with 438 files took two and a half minutes, and a pull request needs several such scans
- Proof tests need an app that can be imported. Apps built inside a function, or with injection libraries, get none or are skipped
- Terraform modules and AWS load balancers are not followed
- The Dockerfiles have not been built
- The PayNest demos use ordinary approvals. Permits are shown separately
