# Status and stop

A user sees which GPUs are billing and releases the right one, even without Claude Code, during an open chat or with an unreliable network.

## Sub-features

- `status-lists` shows managed GPUs and leaves out other sessions.
- `stop-ambiguous` refuses to choose between several GPUs.
- `stop-one` releases only the named GPU.
- `stop-all` releases every managed GPU and nothing else.
- `stop-network-blip` retries after a failed status check.
- `stop-open-chat` releases the GPU under an open chat and never requests another.

## How to get to it (user POV)

- Run `cogpu status` or `cogpu --status`.
- Run `cogpu --stop`, `cogpu --stop --gpu G4` or `cogpu --stop --all`.

## Driving it with verify.py

Preconditions:

- An A100, a G4 and a T4 session that cogpu does not own already exist. Claude Code is not installed.

- **Look.** Run `verify.py run stop`. The status output lists A100 and G4, not T4.
- **Stop without a name.** Exit code 1 and three sessions remain.
- **Stop one.** `--stop --gpu G4` leaves the A100 and the other session.
- **Stop all.** `--stop --all` leaves only the other session.
- **Fail once.** The second `status` call fails. The GPU is still released.
- **Stop under a chat.** The GPU is released, the client ends, and the log has one `new`.
- **Proof.** Read `stop/*.txt` and `stop/*-events.jsonl`.

## Gotchas

- `stop-network-blip` covers a failure inside the retry loop. If the first status check fails, `--stop` skips that GPU and exits 1.
- The Windows launcher has its own shutdown code in `lib/windows.py`. It does not retry a failed status check, and this feature does not cover it.
- cogpu owns the names `cogpu`, `cogpu-a100`, `cogpu-g4`, `cogpu-h100` and `cogpu-l4`. It stops any session with one of these names.
