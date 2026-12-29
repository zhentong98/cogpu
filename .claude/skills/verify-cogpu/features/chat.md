# Chat

A user opens Claude Code, OpenCode or Codex on a Colab GPU, reconnects while the GPU is kept, shares it between windows and leaves it on a shutdown timer.

## Sub-features

- `chat-start` opens Claude Code with the exact arguments after `--`.
- `chat-reply` carries a message through the forwarded port with the session header.
- `chat-park` starts the 15 minute timer on exit and keeps the GPU.
- `chat-reuse` reconnects to the same GPU and cancels the timer.
- `chat-change-model` runs another model on the same GPU. `chat-change-model-cancel` keeps the old one after Ctrl+C, and `chat-change-model-fails` releases the GPU when that fails.
- `chat-opencode` and `chat-codex` chat through the same port when Claude Code is not installed.
- `english-only` shows no Chinese to an English user, from help to shutdown.
- `doctor-agents` passes with any one agent installed.
- `model-too-big` refuses a named model that cannot fit the chosen GPU before contacting Colab.
- `model-named` marks a named model as untested, picks a GPU it fits and sends its pinned files to the machine.
- `check-invalid` explains how to write a model name.
- `drive-enter` answers the Google Drive prompt from the chat window.
- `chat-shared` lets two windows share one GPU and starts the timer after the last one.

## How to get to it (user POV)

- Run `cogpu`, `cogpu --gpu L4` or `cogpu -- -p 'prompt'`.
- Run `cogpu opencode` or `cogpu codex`, with their own arguments after `--`.
- Run the same command again within 15 minutes.
- Run it with another model within 15 minutes.
- Run the same command in a second terminal.

## Driving it with verify.py

Preconditions:

- No GPU exists. The stand-in runtime is ready on the first poll.

- **Open a chat.** Run `verify.py run chat more-chats`. `more-chats` holds the checks from `english-only`, `named-model`, `drive` and `shared`, so that both halves run at once. The `CLAUDE` line in `chat/single-01-first-chat.txt` lists `-p` and `two words & more` as separate arguments and contains `"reply": "pong"`.
- **Leave.** `chat/single-events.jsonl` has one `park` and no `stop`.
- **Reconnect.** After the second chat it has one `new` and one `resume`.
- **Change the model.** `chat/single-events.jsonl` still has one `new`. `single-*-change-model.txt` says that the GPU is kept. The only `stop` follows the failed change.
- **Use another agent.** The `AGENT` lines in `chat/agents-*.txt` contain `"reply": "pong"`. OpenCode uses `/v1/messages`, Codex uses `/v1/responses`.
- **Name a model.** `more-chats/named-model-events.jsonl` has one `new` for an A100 and a `launch` with the model in `spec`. The saved check in the box's home stands in for Hugging Face.
- **Use Drive.** `more-chats/drive-events.jsonl` has one `enter` with the line that was typed, after `drivemount`.
- **Share.** `more-chats/shared-events.jsonl` has one `new`, one `ssh` and one `park`. The `park` comes after the second window closes.
- **Proof.** Keep the transcripts and both event logs.

## Gotchas

- The agents are stand-ins. They prove the settings cogpu passes, not that a real agent and model work together.
- `verify.py` has no network. To see `cogpu check` read Hugging Face, run it on a real model name.
- The timer itself runs on the Colab machine. `park` proves that cogpu asked for it, not that the machine shut down.
- The stand-in only reports that another model is running. See [Machine](./machine.md) for one that is really replaced.
- `verify.py` cannot show a timer that fires or a computer that loses power. See [Machine](./machine.md).
- Set `COGPU_FAKE_WINDOW` to keep a stand-in chat open. Create `close-<name>` in the fake folder to end it.
