# Decisions

Each entry: what was chosen, and why.

1. **Two full copies of PayNest** (`demo/paynest-safe`, `demo/paynest-unsafe`) so `moneypath diff BEFORE AFTER` works on plain folders. A test proves they differ by exactly one setting.
2. **PayNest runs as local Python processes**, using the real Compose settings with host names rewritten to 127.0.0.1. Docker is not needed. The runner refuses any other host.
