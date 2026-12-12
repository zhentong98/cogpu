[Home](../../README.md) &nbsp; / &nbsp; 02 &nbsp; Commands &nbsp; · &nbsp; [简体中文](../../docs/zh-CN/usage.md)

# Commands and billing

## Pick a session

| Goal | Command | What happens |
| --- | --- | --- |
| Explore safely | `cogpu --help` or `cogpu --gpu` | Local help only |
| Start or reconnect | `cogpu` | Prefer a matching model and reuse the current runtime |
| Choose a GPU | `cogpu --gpu A100` | Request this model of GPU if unavailable locally |
| Wait for capacity | `cogpu --wait` | Try G4 then A100, with 60 seconds between rounds |
| Wait for one type | `cogpu --gpu G4 --wait` | Only request G4 |
| Use the alternative model | `cogpu --atomic` | Select AtomicChat with llama.cpp |
| Restore a chat | `cogpu --resume` | Open the local history picker in the current project |
| Forward Claude arguments | `cogpu -- -p 'Hello'` | Pass arguments after the separator unchanged |

The default new allocation tries G4, A100, H100 and L4, prioritizing the last successful type. Waiting ignores this preference. A pending API call may run past the 30-minute retry window. Unknown options can reach Claude after allocation. Use `claude --help` for Claude's flags.

## Model and context

A fresh installation uses vLLM. To prefer AtomicChat on this Mac, run the following after installation. Set the value to `normal` to return to vLLM. Explicit `--normal`, `--atomic` or `--model` flags override this plain-text setting.

```sh
printf '%s\n' atomic > "$HOME/.local/share/cogpu/default-model"
cogpu --help
```

| Option | Tokens per chat |
| --- | ---: |
| `--context auto` | 256K on a new A100 running AtomicChat, otherwise 64K. Reconnects use the live capacity |
| `--context 64k` | 65,536 |
| `--context 128k` | 131,072 |
| `--context 192k` | 196,608 |
| `--context 256k` | 262,144 |

Sizes above 64K require AtomicChat and select A100. If you have another GPU, requesting an A100 can start a second billable runtime. For example, use `cogpu --atomic --gpu A100 --context 128k --resume` to limit a chat.

A smaller request caps only the new client. To grow a smaller running server, exit all chats on that GPU normally and reconnect with the larger size during the grace period. Avoid `--stop` if you want to reuse the current VM. Growth requires an idle, recognized model process. If loading fails, the launcher attempts to restore the previous size.

## One card or two?

Open another terminal in the same or a different project and repeat the same model and GPU selection. Each Claude process has separate history. The last chat to leave starts the idle timer. On A100 up to two requests can generate together. Further requests queue.

To keep an A100 and request another GPU, open a second terminal and run `cogpu --gpu G4 --wait`. A second allocation depends on capacity and account limits. Each runtime has its own model, SSH connection and timer. Their memory does not combine.

## Storage

| Option | Behavior on a fresh VM |
| --- | --- |
| Default or `--no-drive` | Download from Hugging Face to temporary storage |
| `--drive` | Authorize Drive, restore a verified cache or download and save in the background |

Drive caches live under `My Drive/cogpu/vllm/<revision>/` or `My Drive/cogpu/atomic/<revision>/`. Keeping both takes about 82 GB. Restores copy up to two files at once with checksums. Uploads are sequential. Joining an existing runtime does not change its cache policy or trigger an upload.

## Monitor and stop

```sh
cogpu --status
cogpu --monitor --gpu A100 --once
cogpu --stop --gpu A100
```

Omit `--once` for continuous monitoring. Ctrl+C in the monitor only closes the monitor. GPU memory usage and utilization measure different things. Generation speed includes all requests and reasoning. A dash means no sample was available.

| Event | Billing |
| --- | --- |
| GPU allocated, including setup and authorization | Running |
| Last chat exits normally | Running for another 15 minutes |
| Upload still active after 15 minutes | May run for up to 40 minutes total after exit |
| `cogpu --stop` | Stops the sole managed VM. With several, select a GPU |
| `cogpu --stop --all` | Stops all reserved sessions and interrupts uploads |

Check `colab usage` for the account-wide rate and assignments. A timer can fail. Confirm shutdown with `colab sessions`.

---

[← Installation](../../docs/en/getting-started.md) &nbsp; · &nbsp; [Hardware →](../../docs/en/hardware.md)
