---
name: verify-cogpu
description: Install cogpu into a disposable home and drive its CLI like a user, on this machine and in fresh Linux containers, without Google or a GPU. Use to prove a change to install, doctor, chat, web, --wait, settings, status or --stop, to reproduce a user-visible bug, or to check a release before publishing.
---

# Verify cogpu

cogpu is a short-lived CLI that starts a background owner process. `scripts/verify.py` packs the working tree, installs that archive with npm, and runs each feature in its own HOME. Uncommitted changes are included.

Only the external boundary is replaced. `scripts/fakes/` stands in for `colab`, `ssh`, `claude`, `codex` and `opencode`, and shortens pauses of 60 seconds or more. The launcher, Python modules, `ssh-keygen`, shells and pseudo-terminals are real. The stand-in `claude` sends a request through the forwarded port.

Run every command from the repo root.

## Launch

```sh
python3 -B .claude/skills/verify-cogpu/scripts/verify.py run
```

This drives all features in about a minute on an idle machine. Name features to run fewer, such as `run wait stop`. Each result line is `PASS` or `FAIL`, the check ID and what a user would notice. The exit code is 1 when any check fails.

Fresh Ubuntu 24.04 and Debian 12, without network access while cogpu runs:

```sh
python3 -B .claude/skills/verify-cogpu/scripts/verify.py linux
python3 -B .claude/skills/verify-cogpu/scripts/verify.py linux ubuntu:26.04 --feature install --feature wait
```

The first run builds one image per distribution. Any Debian-based image name works.

Real SSH, the real remote code and both shutdown timers, against a container that plays the Colab machine:

```sh
python3 -B .claude/skills/verify-cogpu/scripts/verify_colab.py
```

It takes about a minute. Run it for any change to `lib/remote/`, SSH or shutdown. See `features/machine.md`.

The control page in a real browser, in English and Chinese at once. It needs Google Chrome:

```sh
python3 -B .claude/skills/verify-cogpu/scripts/click.py --out DIR
```

Run it for any change to `lib/web.html` or `lib/web.py`, then look at the screenshots. `scripts/record.py` films the README demos in the same way.

Windows runs on GitHub Actions, through `scripts/verify_windows.py`. See `features/windows.md`.

## Doctor

```sh
python3 -B .claude/skills/verify-cogpu/scripts/verify.py doctor
```

Read-only. Run it first when results look wrong. It checks local tools, Docker, the version under test and system load. It also warns about a real cogpu session. Never signal that process, and do not edit `bin/` or `lib/` in the checkout it runs from. Use a Git worktree instead.

## Drive

Read `features/README.md`, then the file for the feature you changed. To add a check, extend that feature's function in `verify.py`:

- `new("name")` creates a disposable user. `fakes=(...)` leaves tools out. `own_prefix=True` skips the preinstalled package.
- `box.cogpu("--gpu", "L4")` runs a command and records it. `box.start(...)` runs one in the background.
- `Terminal(box, "settings")` types into an interactive shell. Use `send`, `until`, `prompt` and `close`. Use it for Ctrl+C, menus and closing a window.
- `box.fault("new", "HTTP 503 Service Unavailable")` makes the next allocation fail. `status` and `poll` work the same way. A line of `ok` lets one call through. `COGPU_FAKE_SLOW=4` makes each allocation take 4 seconds.
- `box.events("new")` lists GPU requests. `box.cards()` lists GPUs that are still billing.

Never call a real `colab` from a check. The harness refuses to start if one is reachable.

## Evidence

Results go to `.scratch/verify/<time>/`, which Git ignores. Use `--evidence DIR` to choose another folder.

- `report.json` holds every check. Container runs have one folder per distribution.
- `<feature>/<user>-NN-<step>.txt` holds the command, exit code, stdout and stderr, or the terminal transcript.
- `<feature>/<user>-events.jsonl` holds every call that reached Colab or SSH.

A proof needs the command and its effect. For billing, check the event log and `box.cards()`, not only the message on screen. Report a `FAIL` with its evidence file. Never relax a check to make it pass. Known product failures are listed under Gotchas in each feature file.

## Cleanup

Each run stops only the owner processes that it started, then deletes its temporary homes. Containers are removed on exit. Evidence stays. A `note:` line names any SSH folder that cogpu itself left behind. `/tmp/cogpu.*` folders belong to sessions of 0.1.0-beta.7 or older, so leave them alone.

The container images stay for faster reruns. Remove them with `docker image rm cogpu-verify:ubuntu-24-04 cogpu-verify:debian-12 cogpu-verify:colab`.

## What this does not prove

State these gaps when you report a result.

- **Real Colab.** Google login, allocation, model download, inference and Google's own SSH relay and shutdown call. A run with a real GPU costs money and needs the user's approval each time.
- **Windows 11.** The Windows runs use Windows Server 2025. Google login and notifications need a person at a Windows PC.
- **A new Mac.** The macOS run uses an empty HOME with the installed Node.js and Python. It does not cover installing those, or a Mac that has only the system Python.
- **Installing dependencies.** The images already contain Node.js, Python, curl and OpenSSH. Installing the Colab CLI and Claude Code is not covered.
