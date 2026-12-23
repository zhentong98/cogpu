# Windows

A Windows user installs the tools with `cogpu setup`, chats from PowerShell and leaves by Ctrl+C or by closing the window, without a GPU that keeps billing.

## Sub-features

- `doctor-before`, `setup`, `doctor-after`, `setup-again` install the real Colab CLI and Claude Code on a clean machine.
- `chat-reply`, `chat-park`, `chat-reuse`, `stop` cover one normal chat from start to release.
- `live-progress`, `live-exit` cover what the window shows during a download and after a chat.
- `drive-enter` covers the Enter key at the Google Drive prompt.
- `cancel-wait`, `cancel-download`, `cancel-download-prompt`, `cancel-drive` cover Ctrl+C.
- `close-window-wait`, `close-window-download`, `close-window-drive`, `close-window-chat` cover closing the window.
- `allocate-lost-reply`, `allocate-lost-status` cover a network error right after Google assigns a GPU.
- `stop-network-blip`, `wait-network-blip`, `wait-client-gone` match the checks for macOS and Linux.

## How to get to it (user POV)

- Run `cogpu.cmd setup`, then `cogpu.cmd doctor` in a new PowerShell window.
- Run `cogpu.cmd --gpu L4` or `cogpu.cmd --gpu A100 --wait`.
- Press Ctrl+C, or close the PowerShell window.

## Driving it with verify_windows.py

Preconditions:

- The branch is on GitHub. Pushing publishes it, so ask the user first.
- The `verify windows` workflow runs on each push that changes `lib/`, `bin/`, `package.json` or `scripts/`. Start it by hand with `gh workflow run verify-windows.yml --ref <branch>` once the workflow is on `main`.

- **Run.** Read the result with `gh run list --workflow verify-windows.yml`, then `gh run download <id> -D <folder>`.
- **Set up.** The `setup` job answers each question in a real console. `doctor-after` prints `Local checks passed`.
- **Close the window.** The `run` job closes the pseudo-console. Windows sends the same event as for a closed window. A safe result has a `park` or `stop` event, or no GPU.
- **Proof.** Read `evidence-run/<check>-events.jsonl` with the matching text file. `report.json` lists the GPUs that are still billing.
- **On your own Windows PC.** `python -B .claude/skills/verify-cogpu/scripts/verify_windows.py run` is offline and safe. The `setup` command refuses to run outside GitHub Actions because it installs software.

## Gotchas

- Known failure: `close-window-chat` and `close-window-download`. The owner shares the console, so Windows ends it before it can start the timer or release the GPU.
- Known failure: `allocate-lost-reply` and `allocate-lost-status`. `run_service` sets `managed` only after allocation, so an error in between skips the release.
- Known failure: `stop-network-blip`. `stop` in `lib/windows.py` gives up on the first failed status check.
- Known failure: `wait-network-blip`, `wait-client-gone` and `cancel-download-prompt`, as on macOS and Linux.
- The machine is Windows Server 2025 with Node.js and Python already installed. It does not cover Windows 11, notifications or Google login.
