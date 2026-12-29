[Home](README.md) &nbsp; / &nbsp; 08 &nbsp; Contributing &nbsp; · &nbsp; [简体中文](docs/zh-CN/contributing.md)

# Contributing

Open a pull request against `main`. Run `python3 -B -m unittest discover -s tests` and `shellcheck -S warning bin/cogpu install.sh`. Tests use temporary directories and loopback sockets. Keep private logs, credentials and model weights out of Git. Use [private reporting](SECURITY.md) for security concerns.

The [workflow](.github/workflows/test.yml) runs on pushes and pull requests. The required `test` check waits for macOS, Ubuntu and Windows. Windows installs the npm archive under a temporary profile and simulates a chat with local stand-ins. Run `node --test tests/windows.test.cjs` and `python -B -X utf8 -m unittest tests.test_windows_e2e tests.test_ssh_recovery` in PowerShell. The [verification guide](.claude/skills/verify-cogpu/SKILL.md) drives the installed command like a user, without a GPU. Live login, GPU allocation and long network sessions need separate verification.

## Change map

| Area | Start here |
| --- | --- |
| Model preparation, argument parsing, shutdown | [Command line](lib/cli.py) · [GPU owner](lib/owner.py) · [Remote worker](lib/remote/launch.py) |
| Active clients and GPU selection | [Chats](lib/chats.py) · [Runtimes](lib/runtimes.py) |
| Claude Code, OpenCode and Codex | [Chat tools](lib/agents.py) |
| Built-in and other models | [Models](lib/models.py) |
| Control page | [Server](lib/web.py) · [Page](lib/web.html) |
| Saved defaults and local checks | [Preferences](lib/preferences.py) · [Doctor](lib/doctor.py) |
| SSH lifecycle | [SSH bridge](lib/ssh_bridge.py) |
| Load and throughput | [Metrics](lib/metrics.py) · [Monitor](lib/monitor.py) |

## Pull request checklist

- Describe the observed behavior, proposed change and user-visible impact.
- Cover error paths, especially accidental allocations and shutdown of another runtime.
- Keep English and Chinese documentation in their respective files. Check the language switch on each page.
- Distinguish fixture results from paid GPU tests. Never request production credentials in CI.
- Resolve review threads and wait for the required `test` check. Only maintainers with write access can merge.

The repository uses an allowlist in `.gitignore`. Add new source paths explicitly and review staged files before committing.

---

[← Security](SECURITY.md)
