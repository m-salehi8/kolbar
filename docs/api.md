# Local contract

The server binds to 127.0.0.1 only. All routes below use /api/v1/. Keep the same port for the session. GET session supplies a masked CSRF token. POST login with the one-time token as a form field and the same-origin Origin and X-CSRFToken headers. Use the returned rotated CSRF token and HttpOnly session cookie. The launch code expires in 180 seconds. Restart to renew it. Session lifetime is eight hours.

GET status returns the project, immutable task bases, tracking state, review and PR metadata and the last 50 events. GET download/{package_id} serves the verified outbound artifact for that ID. IDs and hashes are full lowercase hex.

Send POST as multipart with params containing a JSON object. Add a separate file field only to receive, confirm and patch_preview. Generate one 32-character lowercase hex Idempotency-Key per logical request. Poll GET jobs/{job_id} after 202. Success returns data. Failure returns code, message, status, retryable, correlation_id and next_action. Repeated keys with changed inputs fail. The job index survives restarts. In-memory responses expire after 32 jobs or restart. RECOVERY means inspect status and repeat the same operation with a fresh key and the original artifact if needed. Never infer failure from a lost response.

| Action | Parameters | Effect |
|---|---|---|
| setup | role, target, project_id and channel_id on laptop | Full refs/heads/… target. Internal remote comes only from launcher. |
| task | task_id | Create a worktree from L |
| preview | task_id on laptop | Return token, commit list, changes, warnings |
| export | same, token, approved=true | Recompute pinned endpoints, retain one output |
| recover_export | pid | Finish prepared file |
| receive | expected, approved=true | Whole file SHA-256, quarantine and apply or review |
| confirm | expected, approved=true | Receipt SHA-256 and pending channel comparison |
| review | pid | Refresh, three diffs or conflict stages |
| resolve | pid, finish boolean | Create conflict worktree or validate its committed merge |
| check | pid, tree, trusted=true | Explicit human review and execution of fixed checks |
| approve | pid, token from checks.binding, approved=true | Bind approval to exact review inputs |
| publish | pid, token from approval | Create absent review ref or reconcile same tip |
| pr | pid, number, status | Manual Open, Merged or Closed and fresh U |
| patch_preview | task_id | Check previously selected legacy patch on clean task |
| stage | task_id, token, approved=true | Apply reviewed patch into index without commit |

The CLI uses the same service as the worker. Run python -m backend HOME ACTION 'JSON'. For uploads the local CLI alone takes a path property instead of a multipart file. Setup on internal takes remote from the CLI. No route executes arbitrary commands. Django serves routing, CSRF and same-origin files. DRF handles login validation. SQLite holds a per-channel snapshot, event journal and job index. See architecture.md for transaction boundaries.
