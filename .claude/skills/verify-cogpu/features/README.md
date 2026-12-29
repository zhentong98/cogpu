# cogpu verification map

The maintained source for verifying what a cogpu user sees. Read this index, then follow the file for your feature.

## Baseline preconditions

- `verify.py doctor` exits 0.
- Each check starts with an empty HOME, no GPU and a fresh event log.
- `cogpu` comes from an npm archive of the working tree, not from the checkout or a global install.
- The real Colab CLI is not on PATH. The harness enforces this.

## Driving conventions

- `verify.py` below means `python3 -B .claude/skills/verify-cogpu/scripts/verify.py`, run from the repo root.
- Each feature is one command, `verify.py run <feature>`, except Windows. The bullets describe the user action, its check ID and the result to expect.
- Use a `Terminal` for anything that involves Ctrl+C, a menu or a window. Pipes behave differently.
- Wait for text, an event or a process to end. Do not rely on a fixed sleep.

## Proof and skip reporting

- Cite the check ID and the evidence file.
- Prove billing from the event log and the remaining GPUs.
- Report a check you could not run with the command you tried and the reason. Do not count a similar check in its place.
- A check listed as a known failure still counts as a failure.

## Feature entry contract

Each file has an H1, one paragraph, then four H2 sections in this order: `Sub-features`, `How to get to it (user POV)`, `Driving it with <script>`, `Gotchas`. When a known failure is fixed, remove its Gotchas entry in the same change.

## Features

- [Install](./install.md) covers npm, the source installer, reinstalling and removal.
- [First run](./first-run.md) covers help, missing tools, doctor and mistyped commands.
- [Chat](./chat.md) covers the `chat` and `more-chats` checks: opening, reconnecting, sharing and leaving a chat.
- [Wait](./wait.md) covers waiting for a GPU, cancelling and lost connections.
- [Web page](./web.md) covers the local control page, its chat button and leaving it.
- [Settings](./settings.md) covers the menu, saved defaults and the YOLO confirmation.
- [Stop](./stop.md) covers status and releasing GPUs.
- [Machine](./machine.md) covers SSH, the remote code and both shutdown timers, with a container as the Colab machine.
- [Windows](./windows.md) covers setup, chat, Ctrl+C and closing the window in PowerShell.
