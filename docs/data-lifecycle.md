# Research retention and removal

The Trash workflow preserves a researcher's ability to recover accidental deletion.
This revision also adds **explicit permanent removal from the live workspace**.
It does not silently expire existing research on upgrade.

## Public guest workspaces

`AMPILOT_AUTH_MODE=guest` opens the workspace without an account. The browser's
IndexedDB stores its signed research checkpoint (including files); its HttpOnly cookie
identifies the owner. Other browser profiles cannot read or restore that checkpoint.
People sharing a browser profile share that browser's history. Clearing site data removes
access, and history is not synchronized across devices.

The server holds an isolated execution cache while browser pages or research jobs are
active. Once inactive, the cache expires after 15 minutes; the sweep runs each minute.
A restart keeps unexpired execution caches so a returning browser can recover writes
newer than its last checkpoint. If the cache has expired, the browser restores its signed
checkpoint. Keep the page open until results have been saved.
Storage failures are displayed, and initial storage-write failures block starting research.
A checkpoint from an interrupted task can be restored and retried.

`ops/backup_runtime.py` excludes `guest-tmp` but preserves `guest-signing.key`; keep that
key stable across releases so existing checkpoints remain valid. Existing invited-account
workspaces are preserved and are never assigned to visitors. Feedback is intentionally
retained in the team's `accounts.sqlite`, independently of temporary caches. Export it
with `python tools/accounts.py feedback --output /private/new-feedback.json`.
A submission can include a reply email address, an optional conversation ID and
page, model or language context if the sender opts in. The ID does not provide the
team with the browser's conversation content. Messages and files are not attached.

The removal workflow below also applies to guest workspaces. The browser checkpoint is
updated after a successful mutation. Runtime caching is temporary storage, not offline
execution or a guarantee about third-party model-provider retention.

## Researcher workflow

1. Move the research to Trash. Its active tasks are cancelled.
2. In Trash, choose **Permanently delete** and type `DELETE`.
3. The authenticated endpoint `POST /api/studio/trash/{thread_id}/purge` requires
   `{"confirm_thread_id": "the exact thread ID"}`. It refuses active research,
   running workers, another account's records, and attachments outside the research's
   own `studio-files/<thread_id>` directory.
4. The database transaction removes the thread, messages, tasks, source associations,
   proposals, decisions, questions, attachments, research items, notes, documents and
   version/review records. Foreign keys stay enabled; a future unhandled relationship
   aborts rather than silently leaving an inconsistent database.
5. File removal runs after commit. A durable cleanup job remains if filesystem removal
   fails. The response reports `files_pending`; maintenance can retry cleanup.

The ordinary application recovery flow cannot undo this action. It does **not** remove
external backups, previously downloaded files, shared literature-library records,
separately submitted feedback, telemetry or provider logs. Operators must define those
retention policies separately. File deletion, SQLite `secure_delete` or `VACUUM` alone
cannot promise forensic erasure of SSD blocks, snapshots or backups. No regulatory
compliance claim follows from this endpoint.

## Optional 30-day maintenance

The command is **preview-only by default**, for one account database at a time:

```sh
python ops/maintain_trash.py /absolute/workspace/studio.sqlite --days 30
```

After reviewing the list and stopping all server processes/writers, an operator can
explicitly apply removal:

```sh
python ops/maintain_trash.py /absolute/workspace/studio.sqlite --days 30 --apply --server-stopped
```

The `--server-stopped` flag is an operator assertion, not automatic process detection.
Only explicitly trashed items meeting the age cutoff qualify; archived items do not.
Choose an appropriate documented retention policy before scheduling this command.
No scheduler or hosted retention setting is changed by this source revision.

## Persistence, backups and availability

The workspace connection enables WAL, foreign keys and a 15-second busy timeout. It
retains SQLite's FULL synchronous setting; NORMAL is not set on this workspace path.
The existing `tools/runtime_archive.py` and `ops/docker_runtime.sh` provide stopped-service
backup and restore. Restoring into an existing nonempty runtime is refused. Follow
`docs/full-ai-deployment.md` and test recovery on a separate installation.

`python ops/benchmark_workspace.py --operations 400 --workers 8` exercises actual
StudioStore calls on a disposable synthetic database. The report in
`docs/reproducibility/workspace-benchmark-20261019.json` records the environment, every
attempt, errors and P95. It is a local microbenchmark, not the supplied 1,200/180 QPS
claim, not a production concurrency guarantee, and not evidence of high availability.

The semantic corpus retriever has an explicit lexical fallback. Provider outages can
still stop model-dependent work; stored material remains separately inspectable. A
replicated recovery service or PostgreSQL migration requires separate implementation
and operational failover testing. This revision does not claim those integrations exist.
