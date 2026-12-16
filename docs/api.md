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

## Direct local checkouts

Only the console selects a trusted working directory. Use --company PATH on the receiver and --laptop PATH --pairing CODE on the sender. Use a separate --home for each channel. Pairing pins the receiver's current commit and branch. The following operations replace the task workflow for these channels.

| Action | Parameters | Effect |
|---|---|---|
| history | offset (default 0) | Up to 50 commits in topological order, pending count and reachability |
| inspect_commit | oid, restore (optional) | First-parent diff or restoration preview against current HEAD |
| preview | oid | Select a reachable descendant of the last completed output |
| export | oid, token, approved=true | Verify the preview and persist the artifact before advancing the cursor |
| rollback | oid, expected, approved=true | Restore a snapshot in a new child of expected HEAD on the laptop |
| receive | file, expected, approved=true | Verify the independent SHA-256 and quarantine before recording a review |
| review | pid | Recheck local HEAD and show the verified range |
| apply_package | pid, expected, approved=true | Require the previewed base and a clean checkout, then fast-forward |

The v1 ZIP contains exactly manifest.json and payload.bundle. The existing task schema uses task_id "direct". The Git v2 bundle carries base..tip, excluding commits reachable from base, including merged history. SHA-1 object IDs are retained. The manifest binds the payload length and SHA-256. The outer SHA-256 must come through a trusted independent channel and is not a digital signature. No application code or deployment commands are run by the direct workflow. Existing v1 size, path, secret and repository restrictions apply.
