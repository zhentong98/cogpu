[Home](README.md) &nbsp; / &nbsp; 08 &nbsp; Contributing &nbsp; · &nbsp; [简体中文](docs/zh-CN/contributing.md)

# Contributing

Open a pull request against `main`. Run `python3 -B -m unittest discover -s tests` and `shellcheck -S warning bin/cogpu install.sh`. Tests use temporary directories and loopback sockets. Keep private logs, credentials and model weights out of Git. Use [private reporting](SECURITY.md) for security concerns.

## Change map

| Area | Start here |
| --- | --- |
| Model preparation, argument parsing, shutdown | [Launcher](bin/cogpu) |
| Active clients and GPU selection | [Chats](lib/chats.py) · [Runtimes](lib/runtimes.py) |
| SSH lifecycle | [SSH bridge](lib/ssh_bridge.py) |
| Load and throughput | [Metrics](lib/metrics.py) · [Monitor](lib/monitor.py) |

## Pull request checklist

- Describe the observed behavior, proposed change and user-visible impact.
- Cover error paths, especially accidental allocations and shutdown of another runtime.
- Keep English and Chinese documentation in their respective files. Check the language switch on each page.
- Distinguish fixture results from paid GPU tests. Never request production credentials in CI.
- Resolve review threads and wait for the required macOS check. Only maintainers with write access can merge.

The repository uses an allowlist in `.gitignore`. Add new source paths explicitly and review staged files before committing.

---

[← Security](SECURITY.md)
