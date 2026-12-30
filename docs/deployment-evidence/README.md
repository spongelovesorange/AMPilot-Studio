# Deployment acceptance, 20 October 2026 UTC

`receipt.json` identifies what passed and what remains untested. Logs are from a
new application virtual environment and fresh npm install in a temporary checkout
on the reference Mac, not an independent machine. Home paths and hostnames are
redacted; SHA256SUMS applies to the public redacted files. No .env, API key, account
password, runtime database or backup archive is included.

`predictors-final.json`, `esm2.json` and `tcsrf-isolated.json` contain real inference
results. Earlier failed checks are retained. Neural model assets and the generator's
Python environment were reused; application dependencies and endpoint/explorer
assets were freshly installed/downloaded. `recovery.json` covers native directories,
not Docker volumes. `agent-synthetic.json` records a subsequent real-provider two-turn tool/readback check. It does not certify a full research workflow.

The source base is recorded in the receipt; newly added deployment tools are pinned
by SHA-256. See ../full-ai-deployment.md for the commands to repeat each capability.
