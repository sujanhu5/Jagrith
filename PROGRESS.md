# Progress

## Done
- Version 1, saved as tag `v1-demo` and branch `v1-saved`
- Version 2 on branch `v2`: approval binding, Kubernetes, SARIF, strict mode, signed permits, audit log, combined changes in the live demo, permit page, 24 new benchmark cases with the first run kept
- Nine outside projects read: six to learn from, three unseen. Results on the Outside code page

## In progress
- Nothing

## Next step
- More outside projects, with expected answers written by someone else

## Known problems
- Misses H008, H009, R009 and false blocks H021, H026, D054 (see benchmark/results/RESULTS.md)
- A login that is optional in one place and required in another is read as missing (outside project I)
- Python 3.12 f-strings with nested quotes cannot be read on Python 3.11. Those files are reported, and the answer is not SAFE
- Terraform modules and AWS load balancers are not followed
- The GitHub workflow has not run on GitHub, and the Dockerfiles have not been built
- The PayNest demos use ordinary approvals. Permits are shown separately
