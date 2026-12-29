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
- **Check tools.** `cogpu doctor` exits 1 and prints `colab:`, `opencode:` and `cogpu setup`. With every tool it prints `本机检查通过`.
- **Start too early.** `cogpu --gpu L4` without Claude Code exits 1. The event log has no `new`.
- **Mistype.** `cogpu stauts` exits 1 and prints `未知命令`.
- **Proof.** Read `first-run/bare-*.txt`, `first-run/no-claude-*.txt` and `first-run/ready-*.txt`.

## Gotchas

- The harness sets `COGPU_LANGUAGE=zh`. `more-chats/english-only` covers an English user from help to shutdown.
- `cogpu setup` asks questions and downloads tools, so no check here runs it. `tests/test_launcher.py` covers its choices.
- The Colab CLI needs Python 3.12. Debian 12 ships 3.11, so `pipx install google-colab-cli` fails there. This check does not install the Colab CLI and cannot catch it.
