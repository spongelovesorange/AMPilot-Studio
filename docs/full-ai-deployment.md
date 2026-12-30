# Deployment capabilities and acceptance

The default Docker image is the CPU workbench. `compose.yaml` explicitly disables
TC-SRF, ESM-2 proposal and ESM-2 dossier paths. Endpoint predictors require the ten
published regressors; a model card alone is not a loaded model. Agent replies require
a configured provider. `/api/health` proves HTTP liveness only.

## Native neural profile

Use Python 3.11 and the README installation steps for the application. Install
`pip install -r ops/neural-app.lock` for ESM-2 in the application interpreter.
Create a **separate Python 3.10 venv** for TC-SRF. Download the source/support package
from the versioned release https://doi.org/10.5281/zenodo.23466117, extract its source,
and follow its README and source manifest. Install that source's
`prot_flow/requirements.txt` in the generator environment. `ops/generator-installed.lock`
records the reference Mac environment; it is an observed freeze, not a cross-platform
solver lock. Keep release source and configuration together rather than mixing an
arbitrary branch with a checkpoint.

The application now distributes `ops/tcsrf-assets.lock.json`: every inference asset
has a SHA-256 and size, pinned to Hugging Face revision
`91dbbb7106deb64ac6cae1e7cb4441a24ba1a7c3`. This is separate from `ops/assets.json`
(endpoint predictors and explorers). Verify or retrieve the generator assets:

```sh
python ops/fetch_tcsrf_assets.py /absolute/tcsrf-source --download
# Also run the release's source-aware verifier, supplied with its support package:
python /absolute/support/verify_assets.py /absolute/tcsrf-source
```

The final generator checkpoint is 1,577,709,539 bytes, SHA-256
`7844641c72de4dc16978c1ee2f898651ae85bd31d4d3c46e33ecd6cd354410d6`.
The release includes supporting compressor and decoder weights. The asset manifest
also pins ESM-2 and SciBERT, including their tokenizers/configurations. Preserve
upstream licenses. `ops/full-ai.env.example` gives every neural path and enable flag;
replace the absolute paths and merge these settings into your private `.env`.
The example itself is not a certification that every platform has been tested.

With the configured variables exported into your shell, run:

```sh
python tools/deployment_smoke.py --require workspace predictors esm2 tcsrf \
  --output /absolute/new-capability-report.json
```

No environment file is automatically loaded by this checker. It rejects proxy ESM-2
outputs, requires ten fitted predictor artifacts, and requires an actual TC-SRF
sequence through the application's adapter. It writes failures and exits nonzero
if any requested capability fails. It does not certify biological performance.
For the complete product wrapper and repeatability, run
`tools/verify_product_seed_replay.py --output-dir /absolute/new-replay --count 2 --seed 0`.
That is a separate check from the single adapter call.

For agent acceptance, sign in to an isolated test workspace, ask it to calculate
properties of a synthetic peptide, inspect the saved tool call and result, and test
a follow-up referencing that result. Preserve the app revision, provider/model ID,
status, and redacted tool evidence. Do not label provider connectivity alone as
agent/tool-loop acceptance. No provider call is made by `deployment_smoke.py`. A separately executed two-turn
provider/tool check is recorded in `docs/deployment-evidence/agent-synthetic.json`.

## Docker accounts and private volume backup

The image includes `tools/accounts.py`; an extra account-script mount is unnecessary:

```sh
docker compose run --rm ampilot python tools/accounts.py create owner --admin --claim-local
```

Back up the named volume with the application stopped, using the same Compose
project name and configuration as the running application. The host backup directory
must already exist and be writable by container UID 10001 (use a restricted ACL or
ownership assignment, not world-writable permissions). Backups contain private
research and credentials from the runtime. Keep `.env` separately and private.

```sh
docker compose stop
bash ops/docker_runtime.sh backup /absolute/private-backups/runtime.tar.gz
```

The helper refuses a running Compose service. The archive has a SHA-256 inventory;
every SQLite database is integrity-checked. Backups are exclusive-create and
restore requires an **empty** target volume. It never deletes an existing volume.
For a recovery rehearsal, use a new Compose project to get a distinct empty volume:

```sh
COMPOSE_PROJECT_NAME=ampilot-recovery bash ops/docker_runtime.sh restore \
  /absolute/private-backups/runtime.tar.gz
COMPOSE_PROJECT_NAME=ampilot-recovery docker compose run --rm ampilot \
  python tools/accounts.py list
```

Inspect synthetic attachments and research records in that recovered project before
switching a real deployment. Container paths must remain `/app/.amp_runtime` because
saved references can be absolute. Do not run `down -v` against the original project.
The Python archive roundtrip test is not a Docker volume rehearsal; publish the latter
only after running these commands with a Docker daemon.

## Data transmission boundary

Research storage is local. Agent calls may transmit user prompts, selected conversation
history, selected document excerpts, tool schemas and tool outputs to the configured
LLM endpoint. Optional literature/reference searches send their queries to external
services. Downloads contact asset hosts during setup. Cloudflare Tunnel terminates
public HTTPS through Cloudflare. Server operators can access stored research.

Local neural inference can use already downloaded assets with the Hugging Face offline
flags, but those flags do not disable agent/provider or research-service network calls.
For confidential work, review provider retention, access and transfer terms, configure
an appropriate local provider if required, and independently test network isolation.
“Locally hosted” must not be described as “fully offline”.
