[Home](../../README.md) &nbsp; / &nbsp; 05 &nbsp; Troubleshooting &nbsp; · &nbsp; [简体中文](../../docs/zh-CN/troubleshooting.md)

# Troubleshooting

> [!IMPORTANT]
> First run `cogpu --status` and `colab sessions`. A disconnected window can leave a billable runtime behind. Check the GPU type before stopping it.

## Setup and allocation

| Symptom | First check | Next step |
| --- | --- | --- |
| Windows command missing | `Get-Command cogpu.cmd -All` | Reopen PowerShell and check that the directory from `npm.cmd prefix -g` is on PATH |
| Windows dependency missing | `cogpu.cmd doctor` | Run `cogpu.cmd setup`, reopen PowerShell and run `cogpu.cmd login` |
| macOS or Linux command missing | `type -a cogpu` | Open a new terminal or check the PATH entry |
| Source checkout missing | Verify the original directory is mounted | Rerun `./install.sh` from its new location |
| Login failed | `cogpu login`, or `cogpu.cmd login` on Windows | Follow Google's sign-in flow |
| Allocation returned 503 | Check existing assignments and account setup | If the account is new to Colab, open [colab.research.google.com](https://colab.research.google.com) once and accept the terms. Otherwise wait or request a different GPU. A 503 does not prove a specific cause |
| Another window uses a different model | The message names that model | Join with the command it shows, or leave every chat and [change the model](usage.md#change-the-model-on-the-same-gpu) |
| SSH connection lost | `colab ssh --help` and `cogpu --status` | Check the CLI version and runtime identity. Keep host verification enabled |

## Chat tools and the control page

| Symptom | Cause | Next step |
| --- | --- | --- |
| `claude` is reported missing, but you use another tool | `cogpu` alone opens Claude Code | Run `cogpu opencode` or `cogpu codex` |
| Codex warns about missing model metadata | Codex does not know this model | Ignore the warning |
| OpenCode runs commands without asking | This is its default | Start it with `cogpu opencode --safe` |
| The page says to open the full address | The address has no key, or the browser lost its cookie | Open the whole address that `cogpu web` printed |
| The page stopped responding | Its terminal was closed | Run `cogpu web` again. The GPU stays on for 15 minutes |
| The page says that OpenCode is too old | The page needs OpenCode 2 or later | Run `opencode upgrade --major`, then `cogpu web` again |
| The page or terminal is in the wrong language | It starts in your system's language | Use the button at the top right, or run `cogpu config language en` |
| The page cannot reach Colab | The network is down or the Google sign-in has expired | Check your network. Then press Ctrl+C in the terminal and run `cogpu login` and `cogpu web` |
| The GPU went off while the page was open | The model wrote nothing for 30 minutes | Turn it on again |

## Choosing or changing a model

| Symptom | Cause | Next step |
| --- | --- | --- |
| `cogpu check` refuses a model | It needs a login, is not GGUF, or supports less than 64K of context | Use a version that the message suggests, or another public GGUF model |
| Answers are slow and the check said that it **is tight** | Some layers run on the CPU | Pick a smaller version, or use an A100 |
| gpt-oss still ends with an error | cogpu already tried five times | Send the message again or use another model |
| The GPU was released during a model change | The change failed, or was cancelled after the first 5 seconds | Start cogpu again. It requests a new GPU |

## Connection refused or SSH 429

Keep the chat open and run `cogpu --status` in another terminal. A 429 can mean that Colab still considers the previous SSH connection active. The bridge retries on the original port at intervals up to 30 seconds without evicting another client or requesting a GPU. Initial startup has a separate timeout. A missing or replaced runtime or a host key mismatch stops reconnection.

After an already-active SSH error, [Windows recovery](../../lib/ssh_recovery.py) can close a stale SSH forward it previously identified. It checks the runtime, local port and remote process before acting. If ownership is unclear, it keeps retrying. Avoid forcing a disconnect while another client may be active.

The GPU may still be billing. Check the previous action before retrying a message. The launcher never replays interrupted requests. To stop using the runtime, select the correct GPU with `cogpu --stop --gpu A100` and check `colab sessions`.

## Slow startup

The clock includes allocation, download, integrity checks and runtime initialization. Drive restoration also transfers the entire model. For a fresh runtime, omit `--drive` to skip authorization and use a direct download. Changing flags does not cancel an upload already in progress.

Open `cogpu --monitor --gpu A100` in another terminal. Reading a long prompt can produce zero output tokens per second. A model loaded in GPU memory may also be idle.

## Image input is not supported

Use `cogpu --atomic` on a fresh runtime. The launcher verifies and loads the matching F16 vision projector (899 MB). A legacy Drive cache can reuse both model shards and download just the missing projector. Restarting a client alone will not upgrade a running text-only service. Check other chats and uploads before shutting down a GPU.

## Input exceeds the context window

A summary request includes conversation history and additional instructions. Retrying the same oversized request can fail again.

1. Preserve your existing conversation. Use `cogpu --resume --fork-session` in the original project, adding the matching GPU and model flags.
2. Use `/rewind` to choose a point before the large input. Restore conversation only to keep current file edits.
3. Run `/compact` on the shorter history. Split large files and tool results into smaller pieces.

New clients use a 64K to 256K window and an 8,192-token output limit. The launcher defaults the automatic compaction threshold to 75% of the client's compaction window when enabled. User overrides and sudden large inputs can still cause overflow. See [Claude Code checkpoints](https://code.claude.com/docs/en/checkpointing).

## Unsupported tools

Third-party model endpoints may reject hosted tools such as web search. Verify basic chat before testing integrations. Do not paste private logs, request headers or prompts into an issue.

## AtomicChat reports a tool reference error

If a 500 mentions `Unexpected content part type tool_reference`, even a short follow-up can repeat the error because the conversation still contains an earlier tool result. The updated gateway renders tool references as text for token counting and generation, preserving tool definitions and images. It leaves local history unchanged.

For an older active gateway, update the launcher, exit all chats on that GPU normally and reconnect during the grace period with `cogpu --atomic --resume`. Select the same GPU if you use multiple runtimes. This does not enable provider-hosted tools.

---

[← Measurements](../../docs/en/benchmarks.md) &nbsp; · &nbsp; [Architecture →](../../docs/en/architecture.md)
