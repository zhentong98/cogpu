# cogpu

Run Qwen4 on a Google Colab GPU from Claude Code on your Mac. Your editor and files stay on the Mac. Claude Code sends prompts, tool definitions and any project context it reads to the remote model over SSH.

[简体中文](README.zh-CN.md) · [Security](SECURITY.md) · [Contributing](CONTRIBUTING.md) · [MIT](LICENSE)

**Beta for macOS.** The command help is in English. Most progress messages and detailed guides are in Chinese. This independent project uses third-party model builds.

## Before you start

- Install Git, Bash, Python 3.10+, OpenSSH, curl, the [Google Colab CLI](https://github.com/googlecolab/google-colab-cli) and [Claude Code](https://code.claude.com/docs/en/setup). The installer configures zsh.
- Review [Colab resource restrictions](https://research.google.com/colaboratory/faq.html). Free runtimes restrict remote control. Use an eligible paid plan with a positive compute-unit balance. Availability varies.
- **Billing starts when a GPU is allocated.** Downloads, startup and idle time count. After the last chat exits, the GPU stays allocated for 15 minutes, or up to 40 minutes during a Drive upload. Check shutdown even after an error.
- Start in an empty folder. Your code, credentials and other context may be exposed to the runtime if Claude reads them. Do not use a project whose contents must stay local.

## Install

Review the scripts before running them. Keep the checkout in place. The launcher in `~/bin` points to it.

```sh
git clone https://github.com/zhentong98/cogpu.git
cd cogpu
./install.sh
export PATH="$HOME/bin:$PATH"
cogpu --help
colab usage
cogpu --status
```

Sign in to Google when the Colab CLI prompts you. The checks above do not request a GPU.

## First chat

The next command can spend compute units. It waits for an A100, downloads about 45.5 GB into the runtime and opens Claude Code. Try a short greeting.

```sh
cd "$(mktemp -d)" && cogpu --gpu A100 --wait
```

Enter `/exit` in Claude Code and wait for the launcher to finish disconnecting. To release the GPU immediately, run these commands in your terminal.

```sh
cogpu --stop --gpu A100
cogpu --status
```

Check `colab sessions` if the account still shows active assignments. The launcher cannot guarantee shutdown after network failures.

## Choose a model

| Command | Runtime | Download |
| --- | --- | --- |
| `cogpu` or `cogpu --normal` | Qwen4 35B-A3B community AWQ build with vLLM | 45.5 GB |
| `cogpu --atomic` | AtomicChat community GGUF with llama.cpp and Repair-LoRA | 35.4 GB |

Both configurations use a 65,536-token context. To resume a conversation, return to its project directory and add `--resume` to the command for the model you want. Use `/rewind` to shorten an oversized conversation before retrying `/compact`. A single long tool result can still overflow the window.

## Common commands

| Command | Behavior |
| --- | --- |
| `cogpu --gpu` | List GPU options locally |
| `cogpu --wait` | Try G4 then A100 in rounds for up to 30 minutes |
| `cogpu --drive` | Opt into Google Drive caching on a new runtime |
| `cogpu --gpu G4 --wait` | Wait for G4 while keeping an existing A100. Each GPU bills separately |
| `cogpu --monitor --gpu A100` | Show load and aggregate throughput |
| `cogpu --status` | List managed GPUs and account usage |
| `cogpu --stop --all` | Stop all managed runtimes, interrupting uploads and chats |

Multiple chats can share one model. A different GPU can run a different model. Reserve the names `cogpu`, `cogpu-a100`, `cogpu-g4`, `cogpu-h100` and `cogpu-l4` for this tool. It manages and can terminate sessions with these names.

A100 has been used for Claude Code conversations. L4 has been tested with direct vLLM requests. G4, H100, simultaneous live GPUs and cross-runtime Drive restores still need validation. CI uses local fixtures and does not allocate GPUs.

## More information

[Installation and removal](docs/getting-started.md) · [Usage](docs/usage.md) · [Hardware](docs/hardware.md) · [Measurements](docs/benchmarks.md) · [Troubleshooting](docs/troubleshooting.md) · [Pinned model sources](docs/architecture.md)

MIT covers the launcher. Model weights, runtimes and hosted services have their own licenses and terms. No weights are bundled.
