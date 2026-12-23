# Where the project stands

Online since 23 December 2026: <https://jagrith.sujanhu96.workers.dev>

## Works
- **Check a project**: nine examples to change, your own code, a folder, ZIP or GitHub link. Routes, missing checks, fixes scanned again, proof tests, undo
- **Pull requests**: as a GitHub Action, on the command line, and live on the site. It ran for real on GitHub: pull request 1 was blocked at line 68
- **AI agents**: payment tools of seven agent libraries, their built-in approvals, fixes and tests. A real AI agent to trick
- **Approvals**: the approval desk with PINs and a sealed log, signed permits, and live rooms shared by several devices
- **Results**: 124 made-up changes, 44 small AI programs and 20 projects by other people, with every first run kept

## Not done
- No outside developer has judged it yet. The guide is [docs/TRY_IT.md](docs/TRY_IT.md)
- More outside projects, with expected answers written by somebody else

## Known problems
- In three tries the real AI model, glm-4.7-flash, paid one honest refund and fell for neither of two tricks. That is too few to say how often it can be tricked
- In a new browser the first check takes 7 to 15 seconds while Python starts, and a real pull request took about a minute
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
