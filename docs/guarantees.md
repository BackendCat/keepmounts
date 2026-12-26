# Guarantees

Each line is a promise that you can notice to be broken. "Proof" means that the compiler has checked it for every input. "Tests" means that somebody could still find a case that nobody tried.

A program that stops everything would keep most of these promises. So the page also promises what goes through.

## Stop before data gets out of sight

| Promise | Held by | Where |
|---|---|---|
| For two given lists of mounts, the comparison accepts exactly if each checked folder, and every path below it, has the same storage in both | proof | `together` in `specs/Lib.antt`, `all_roots` in `src/lib.rt` |
| The lists are what Docker and Compose really mount | tests, 200 random updates with real containers | `tests/deploy.py` |
| A renamed project, service or volume stops the update | tests | `tests/everyday.py` folder_renamed, built_image, project_renamed, service_renamed, env_file |
| A missing folder of the host stops it, and Docker does not make an empty one | tests | `tests/everyday.py` folder_missing |
| A new image that keeps its data in another `VOLUME` or `PGDATA` stops it | tests, with the declarations of 34 public images | `tests/updates.py`, `tests/losses.py` |
| A new mount over a part of the old data stops it | proof, and tests for reading the mounts | `subtree`, `tests/losses.py` child |
| A new config or secret file that hides all or part of a live volume or blocks the mount stops the update | tests | `tests/test_preview.py` |
| With the right to look into the container, a folder that was replaced under the same name stops it | tests | `tests/everyday.py` folder_replaced |
| On the first start of a service that runs `postgres`, it notes a `PGDATA` in an unnamed volume, in memory or in the container itself. A backup job from the same image gets no note | tests | `test_preview.py` first_pgdata cases, [limits](usage.md#first-start) |
| Without a container to compare with, it says which storage will be new | tests | `tests/everyday.py` first_start, after_down |

## Start what is fine

| Promise | Held by | Where |
|---|---|---|
| A stopped `docker run` container can be compared with `--from`. A running one or a changed volume stops the update | tests | `test_from_stopped`, `tests/everyday.py` from_stopped |
| An update that keeps the storage passes without a word | tests, 65 services with the declarations of 34 public images | `tests/updates.py` |
| It passes for stopped and crashed services, replicas, profiles, several files, `include`, secrets, built images and a project moved with nonempty folders | tests, with Compose 2.17.3 (which has no `include`), 2.40.3, 5.0.2 and 5.8.0 | `tests/everyday.py` |
| Ctrl-C during the check ends a loop in a script too, so the next project is not started | tests | `test_interrupt_ends_the_loop` |
| Compose gets the same arguments, and takes the place of the process, so signals and the exit status are its own | tests | `tests/test_command.py` |

## Do no harm

| Promise | Held by | Where |
|---|---|---|
| With `--check`, `--after-down` and `--demo` no container is started, stopped or changed | tests | `test_repair_and_retry`, `tests/everyday.py` expect |
| After a stop every container is the same as before | tests | `tests/deploy.py` replace, `tests/everyday.py` expect |
| It writes no file and changes no Compose file | nothing, but the program has no call that writes | |
| `--yes` is refused, since Compose would delete a changed volume without a question | tests | `tests/everyday.py` volume_options |

## Together

| Promise | Held by | Where |
|---|---|---|
| After `--override`, the next check compares with the new container. Going back to the old storage then stops too | tests | `tests/history.py` |
| One service with a problem stops the whole command | tests | `tests/everyday.py` one_service |
| The command that it prints for a renamed project keeps all other arguments, and passes | tests | `test_repair_and_retry`, `tests/everyday.py` folder_renamed |

## What it relies on

- **The specification** in `specs/Lib.antt`: a mount decides where its target and all paths below it are stored, until another mount begins. Whoever wants to trust the proof has to agree with this file.
- **The Rattle compiler and its library.** Rattle is a research preview. A build without proofs promises nothing.
- **The answers of Docker and Compose.** `docker compose config` has to describe what `up` does next. If a later version of Compose hands volumes on in another way, a wrong answer is possible in both directions.
- **Names of volumes.** The same name counts as the same storage.
- **Nothing changes meanwhile.** Compose reads the files again when it starts, usually within a second. There is no lock. A change of a file, an image or a container in that time is not noticed.
- **The rights of the user.** Without root, Linux does not show the files of most containers. Then an existing folder at the same path counts as the same. A folder that the user may not enter counts as the same too.

## What it does not promise

- **That the data is good.** It compares places and reads no file. Test your backups.
- **That the new version can read the old data.** Read the upgrade guide of the image.
- **That it notices every move of data inside an image.** It knows `VOLUME` and `PGDATA`, and no configuration of an application.
- **That a stop means a loss.** It may stop at a change that you want. `--override` is for that.
- **That it remembers.** It compares with the containers that exist now. After `docker compose down`, or after a second start with other storage, the older place is not known any more.
