# First run

A new user explores the command, learns which tools are missing and gets a clear refusal before anything is billed.

## Sub-features

- `help-local` shows help, GPU choices, settings and version with no dependencies.
- `doctor-missing` names each missing tool.
- `chat-blocked` refuses to request a GPU without Claude Code.
- `doctor-ready` passes when every tool is present.
- `typo` refuses an unknown command.
- `status-empty` reports `off` when there is no GPU.
- `local-commands-no-gpu` requests nothing during these commands.

## How to get to it (user POV)

- Run `cogpu --help`, `cogpu --gpu`, `cogpu config` or `cogpu --version`.
- Run `cogpu doctor` or `cogpu status`.
- Run `cogpu` before installing the other tools.

## Driving it with verify.py

Preconditions:

- One user has no Colab CLI or Claude Code. One lacks only Claude Code. One has everything.

- **Explore.** Run `verify.py run first-run`. `help-local` passes with exit code 0 for all four commands.
- **Check tools.** `cogpu doctor` exits 1 and prints `colab:`, `claude:` and `No GPU requested`. With every tool it prints `Local checks passed`.
- **Start too early.** `cogpu --gpu L4` without Claude Code exits 1. The event log has no `new`.
- **Mistype.** `cogpu stauts` exits 1 and prints `Unknown command`.
- **Proof.** Read `first-run/bare-*.txt`, `first-run/no-claude-*.txt` and `first-run/ready-*.txt`.

## Gotchas

- `cogpu setup` and `cogpu login` exist only on Windows. On other systems they exit 1 by design.
- The guides ask for Python 3.10 or later, but the Colab CLI needs 3.12. Debian 12 ships 3.11, so the documented `pipx` step fails there. This check does not install the Colab CLI and cannot catch it.
