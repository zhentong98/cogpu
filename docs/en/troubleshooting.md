[Home](../../README.md) &nbsp; / &nbsp; 05 &nbsp; Troubleshooting &nbsp; · &nbsp; [简体中文](../../docs/zh-CN/troubleshooting.md)

# Troubleshooting

> [!IMPORTANT]
> First run `cogpu --status` and `colab sessions`. A disconnected window can leave a billable runtime behind. Check the GPU type before stopping it.

## Setup and allocation

| Symptom | First check | Next step |
| --- | --- | --- |
| Windows command missing | `Get-Command cogpu.cmd -All` | Reopen PowerShell and check that the directory from `npm.cmd prefix -g` is on PATH |
| Windows dependency missing | `cogpu.cmd doctor` | Run `cogpu.cmd setup`, reopen PowerShell and run `cogpu.cmd login` |
| macOS command missing | `type -a cogpu` | Open a new zsh terminal or check the PATH entry |
| macOS source checkout missing | Verify the original directory is mounted | Rerun `./install.sh` from its new location |
| Login failed | Windows `cogpu.cmd login` or macOS `colab usage` | Follow Google's sign-in flow |
| Allocation returned 503 | Check existing assignments and account setup | Wait or request a different GPU. A 503 does not prove a specific cause |
| Model mismatch | Check which model the original window runs | Use `--normal` or `--atomic` with the matching GPU |
| SSH connection lost | `colab ssh --help` and `cogpu --status` | Check the CLI version and runtime identity. Keep host verification enabled |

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
