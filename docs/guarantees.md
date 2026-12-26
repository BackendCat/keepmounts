# Guarantees

## Check storage

| Promise | Held by | Where |
|---|---|---|
| For the supplied plans and root pairs, the decision is true if and only if each pair resolves to equal locations for every finite suffix, including the empty suffix. | proof | `specs/Lib.antt` together, Every, subtree, scoped and `src/lib.rt` all_roots |
| The strict JSON reader accepts exactly the trees in its depth-limited grammar with UTF-8 strings and distinct decoded keys in every object. | proof | `strict/src/lib.rt` strict, `strict/specs/Lib.antt` Strict |
| An unchanged project can pass without any root options or messages from the checker. | tests | `tests/public.py` trial, `test_all_mounts_without_pgdata` |
| The adapter finds changed live subpaths, disappearing mounts and new image volume paths. | tests | `test_live_subpath`, `test_all_mounts_without_pgdata`, `test_non_pg_image_move_even_if_old_directory_stays_mounted` |
| Missing bind sources and a readable device or inode mismatch stop the update. | tests | `test_same_missing_bind`, `test_same_path_evidence`, `test_missing_bind` |

## Together

| Promise | Held by | Where |
|---|---|---|
| A child can hide part of a matching parent. A similarly named sibling outside the requested tree has no effect on its locations. | proof, and tests for translation | subtree, `test_shadow_and_sibling`, `tests/replay.py` check |
| A warning leaves the predecessor in place. Matching deployments can replace it and see their markers. | tests | `tests/deploy.py` replace |
| After override the next check uses the new running copy. Switching back can hide its writes and triggers another warning. | tests | `tests/history.py` history |
| A changed project can be retried with the original file and profile. The preview never executes up. Override runs the supplied command and preserves its status. | tests | `tests/test_command.py` test_repair_and_retry |
| Renewal and the after-down preview break the model's inheritance link. | tests | `test_anonymous`, `test_image_inheritance`, `tests/losses.py` run |

The decision is total over the mathematical inputs. An empty list
succeeds trivially. The program skips tree comparison for a service with
no selected roots. A proof cannot tell whether the list was complete.
Each service gets its own decision. Any service warning blocks the whole
command unless overridden.

## What we rely on

- Read [the specification](https://github.com/BackendCat/keepmounts/blob/v0.1.0/specs/Lib.antt)
  as a model of mount lookup. Each target resets the location to a storage
  identity and offset. Otherwise each path component extends it. A volume
  name denotes the same local volume throughout. Reuse of a deleted name
  breaks this assumption.
- The Rattle compiler, checker and libraries must implement their contracts.
  A build with proof checking disabled gives no such evidence. Memory can
  run out. Timeouts, unreadable metadata and failed checks can stop a run.
- Docker, Compose and Python must describe and select the intended running
  container, daemon, image and files. Tested with Engine 29.10.0 and
  Compose 5.8.0. Other 5.8 releases must retain these mount rules. The
  adapter, name assignment, witness reporting, host checks and command
  execution have no functional proof.
- Use ordinary paths without symlinks, aliases or intervening mounts.
  Run on the daemon host. A Unix socket can also be a proxy. When
  /proc/PID/root is inaccessible due to permissions, the host check
  accepts the same existing absolute source without verifying live identity.
- Keep the environment, deployment files, image tags, disk mounts and
  containers stable until Compose finishes. There is no lock. Another
  deploy or a directory swap after inspection can invalidate the result.

## What we do not promise

The check predicts replacement even if Compose would keep the container.
Inspect data and test a restore separately. No claim covers contents,
last write, emptiness, permissions, volume initialization, filesystem
links, backup consistency or startup success. An application can change
folders without declaring it. Check the image's migration instructions.

Each invocation starts with the current container. After a forced
deployment, a later clean result cannot recover the previous mapping.
Save old volume names and reconcile any writes before switching again.
The output can disclose service names, paths and volume names. Keep logs
private. Use trusted projects only. Compose can read environment files.
