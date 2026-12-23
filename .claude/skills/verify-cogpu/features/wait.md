# Wait for a GPU

A user waits for a scarce GPU, cancels at any point, or loses the terminal or network, and never pays for a GPU that nobody asked to keep.

## Sub-features

- `wait-retry` tries G4 then A100 and pauses for 60 seconds between rounds.
- `wait-cancel` ends the request on Ctrl+C.
- `wait-close-window` ends the request when the terminal closes.
- `cancel-setup` releases a GPU on Ctrl+C during the model download.
- `cancel-setup-prompt` keeps the prompt until that release has finished.
- `cancel-setup-close` still releases the GPU if the window closes right after Ctrl+C.
- `wait-client-gone` ends the request when a client without a terminal is gone.
- `wait-network-blip` survives one failed status check.

## How to get to it (user POV)

- Run `cogpu --wait`, `cogpu --wait 90` or `cogpu --gpu A100 --wait`.
- Press Ctrl+C or close the window while it waits or downloads.
- Start cogpu from a script or another program.

## Driving it with verify.py

Preconditions:

- `box.fault("new", ...)` makes the first requests fail with a 503. Pauses of 60 seconds take 3.

- **Wait.** Run `verify.py run wait`. `wait-retry` reports the order `G4, A100, G4` and one `pause` event of 60.
- **Cancel.** Ctrl+C in an interactive shell during the pause. The owner process ends, the log keeps one `new`, and no GPU remains.
- **Cancel a download.** Ctrl+C at `10%`. The log shows `stop` and no GPU remains.
- **Lose the client.** Send SIGHUP to a client whose output goes to a file. No further `new` appears.
- **Lose the network.** One `status` call fails after the pause. The wait continues and a chat opens.
- **Proof.** Read `wait/*-terminal.txt` with `wait/*-events.jsonl`.

## Gotchas

- Known failure: `cancel-setup-prompt`. The npm entry point is a Node.js process that dies on Ctrl+C. The shell prompt returns while the GPU is still being released.
- Known failure: `wait-client-gone`. The owner process does not watch its client before the chat is ready, so it can request a GPU for nobody. It then starts the 15 minute timer.
- Known failure: `wait-network-blip`. One failed status check ends the whole wait.
- Run cogpu under an interactive shell, as `Terminal` does. If cogpu itself leads the terminal session, its exit closes the terminal and hides leftover processes.
