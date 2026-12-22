# Progress

## Done
- Version 1, saved as tag `v1-demo` and branch `v1-saved`
- Version 2 on branch `v2`: approval binding, Kubernetes, SARIF, strict mode, signed permits, audit log, combined changes in the live demo, permit page, 24 new benchmark cases with the first run kept

## In progress
- Nothing

## Next step
- Try it on real open-source projects, with labels written by someone else

## Known problems
- Misses H008, H009, R009 and false blocks H021, H026, D054 (see benchmark/results/RESULTS.md)
- The GitHub workflow has not run on GitHub, and the Dockerfiles have not been built
- The PayNest demos use ordinary approvals. Permits are shown separately
