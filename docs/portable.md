# Install on macOS, ARM Linux or an older PC

Unproved means this build lacks Rattle's compiler proof.
The release checks sample inputs against the proved program.
A release may have only the proved archive.

| System | File |
| --- | --- |
| x86-64-v3 Linux (proved) | `keepmounts-0.2.5-linux-x86_64.tar.gz` |
| Apple silicon | `keepmounts-0.2.5-macos-arm64-unproved.tar.gz` |
| Intel Mac | `keepmounts-0.2.5-macos-x86_64-unproved.tar.gz` |
| Linux ARM64 | `keepmounts-0.2.5-linux-arm64-unproved.tar.gz` |
| Older x86-64 Linux | `keepmounts-0.2.5-linux-x86_64-old-unproved.tar.gz` |

## Download and check

Use Python 3.10 or later. Keep `locations` beside `keepmounts`.
When updating, replace both files from the same archive.
The demo needs no Docker.

In an empty folder, sign in with [`gh auth login`](https://cli.github.com/).
On a Mac, `uname -m` prints `arm64` on Apple silicon
or `x86_64` on Intel or under Rosetta. On Linux set `platform` to
`linux-arm64` or `linux-x86_64-old` instead and use `sha256sum -c`.

```sh
platform=macos-$(uname -m)
name=keepmounts-0.2.5-$platform-unproved
file=$name.tar.gz
url=https://github.com/BackendCat/keepmounts/releases/download/v0.2.5
curl -fLO "$url/$file" &&
  curl -fLO "$url/$file.sha256" &&
  shasum -a 256 -c "$file.sha256" &&
  gh attestation verify "$file" --repo BackendCat/keepmounts \
    --source-ref refs/tags/v0.2.5 \
    --signer-workflow BackendCat/keepmounts/.github/workflows/unproved.yml &&
  tar -xzf "$file" &&
  cd "./$name" &&
  ./keepmounts --version
```

Look for `OK` and a successful verification. Stop if either check fails.
The version line ends with "Unproved means this build lacks Rattle's compiler proof."

## If macOS blocks the first command

There is no Apple Developer ID signature or notarization. If macOS
cannot verify the developer, check the file and its origin as above.
Only if you trust it, follow [Apple's instructions](https://support.apple.com/en-us/102445)
under System Settings > Privacy & Security > Open Anyway for the named
program. Retry the command. Leave Gatekeeper on. If macOS reports damage
or malware, stop.

## First example

From the extracted folder run

```sh
./keepmounts --demo
```

You see `could start EMPTY` and `name: "blog_db"`. The demo exits 0.
For live use install Docker Compose 2.17 or later. A Mac and the
Docker Desktop VM can see different paths. A current or planned bind
mount stops the Mac check even with `--override`. This includes configs
and secrets mounted from a file. Check host folders
on the Linux Docker host.
