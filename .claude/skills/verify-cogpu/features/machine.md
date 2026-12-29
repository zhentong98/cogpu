# Machine

A user's messages cross an SSH tunnel to a rented machine. That machine must shut itself down after the last chat, or after the user's computer disappears.

## Sub-features

- `real-ssh-chat` carries a message over a real SSH connection to the real gateway.
- `timer-armed`, `timer-cancelled` and `timer-shutdown` keep the machine on exit, cancel the timer on reconnect and end the machine 15 minutes after the last chat.
- `timer-no-stop` shows that the machine ended itself.
- `idle-chat-kept` keeps an open chat that sends nothing for longer than 30 minutes.
- `lost-computer` ends the machine 30 minutes after every local process is killed.
- `no-orphan-ssh` ends SSH when the owner is killed.
- `host-key` saves the machine's key, and `ssh-reconnect` restores a dropped connection on the same port.
- `cancelled` shows that a message the user cancels leaves the model before it answers.
- `change-model`, `change-removes-old` and `change-same-machine` replace the model of a parked machine without a second GPU. `change-refused` keeps a model that a window uses, and `change-timer` still ends the machine.
- `download-progress` counts the bytes of a file that is still arriving.
- `image` answers a message with an image although the model cannot see it.
- `drive-full` names a full Google Drive and still opens the chat. `drive-left` refuses to change the model while an earlier Drive is connected, and `drive-left-old-model` opens the old model.
- `dead-model` says that the model has stopped, and `dead-model-stop` follows its advice.
- `monitor`, `ssh-status` and `stop` work against the running machine.

## How to get to it (user POV)

- Run `cogpu`, leave it, and run it again within 15 minutes.
- Run it within 15 minutes with `--model` and another model.
- Close the laptop or lose power during a chat.
- Lose the network for a moment during a chat.
- Press Esc before the first word of an answer.
- Run `cogpu --drive` with a full Google Drive.
- Return to a machine whose model crashed.

## Driving it with verify_colab.py

Preconditions:

- Docker is running. Each GPU is a container with cogpu's own code from `lib/remote/`, OpenSSH and a stand-in model server.
- The user's home has spaces and a `%` in its path.

- **Leave and return.** Run `verify_colab.py timer`. The timer runs 45 times faster. `timer-events.jsonl` has two `proxy` entries, one per SSH connection, and no `stop`.
- **Change the model.** Run `verify_colab.py change-model`. vLLM and its helper process end, the stand-in for llama.cpp is installed and answers through a new tunnel. `change-model-events.jsonl` has one `new` and no `stop`.
- **Lose power.** Run `verify_colab.py lost-computer`. The watchdog runs 90 times faster. The client and the owner get SIGKILL. SSH ends at once and the container ends 30 minutes later.
- **Run out of Drive space.** Run `verify_colab.py full-drive`. The stand-in for Drive has one page and it is taken. The case then mounts another Drive to play one that Google did not disconnect.
- **Crash the model.** Run `verify_colab.py dead-model`. The model server is killed during a chat.
- **Lose the connection.** Run `verify_colab.py reconnect`. Only SSH gets SIGKILL. `reconnect-02-status.txt` shows the connection again.
- **Proof.** Keep `report.json`, the event logs and the `-window.log` transcripts.

## Gotchas

- `runtime.unassign()` ends the container. Google's own call and billing are not covered.
- The default model is already on the machine. Installing vLLM and a real download are not covered. `change-model` uses a 4-byte model and skips the archive digests of llama.cpp. The stand-in for Hugging Face reports half of it, waits and writes it.
- The stand-in model servers reject every message with an image, as the real ones do without vision.
- The user side runs on this computer only.
