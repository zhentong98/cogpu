<div align="center">

<img src="https://raw.githubusercontent.com/zhentong98/cogpu/main/docs/assets/cogpu.svg" width="76" alt="">

# cogpu

**Use Claude Code, OpenCode or Codex on your computer. Run Qwen4 and other open models on Google Colab. No local GPU required.**

[![npm](https://img.shields.io/npm/v/%40chentong98%2Fcogpu?color=cb3837)](https://www.npmjs.com/package/@chentong98/cogpu) &nbsp; [![CI](https://github.com/zhentong98/cogpu/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/zhentong98/cogpu/actions/workflows/test.yml) &nbsp; [![MIT](https://img.shields.io/badge/license-MIT-2563eb)](LICENSE) &nbsp; ![Windows](https://img.shields.io/badge/Windows-experimental-0078d4) &nbsp; ![macOS](https://img.shields.io/badge/macOS-supported-555) &nbsp; ![Linux](https://img.shields.io/badge/Linux-supported-555)

[Quick start](#quick-start) · [GPU choices](docs/en/hardware.md) · [Documentation](#documentation) · [简体中文](README.zh-CN.md)

Running a model requires an eligible paid Colab plan with compute units. The two commands below check local dependencies and list supported GPUs without requesting one.

<img src="https://raw.githubusercontent.com/zhentong98/cogpu/main/docs/assets/preview.gif" width="800" alt="Local demo of cogpu doctor checking dependencies and cogpu --gpu listing GPU options">

</div>

**macOS · Linux · native Windows (experimental).** cogpu requests a GPU, starts the model server and connects your local Claude Code, OpenCode or Codex session over SSH. The command help is in English. Most runtime messages are in Chinese. Both English and Chinese guides are available. This independent project uses third-party model builds.

## Before you start

- On macOS or Linux install Git, Bash, Python 3.12+, OpenSSH, the [Google Colab CLI](https://github.com/googlecolab/google-colab-cli) and one of [Claude Code](https://code.claude.com/docs/en/setup), [OpenCode](https://opencode.ai/docs) or [Codex](https://developers.openai.com/codex/cli). On Windows, follow the PowerShell steps below. The source installer adds `~/bin` to your PATH in `.zshrc`, or `.bashrc` if your shell is Bash. The npm option also needs Node.js and npm.
- Review [Colab resource restrictions](https://research.google.com/colaboratory/faq.html). Free runtimes restrict remote control. Use an eligible paid plan with a positive compute-unit balance. Availability varies.
- **Billing starts when a GPU is allocated.** Downloads, startup and idle time count. After the last chat exits, the GPU stays allocated for 15 minutes, or up to 40 minutes during a Drive upload. Check shutdown even after an error.
- Start in an empty folder. Your code, credentials and other context may be exposed to the runtime if the chat tool reads them. Do not use a project whose contents must stay local.

## Quick start

### Native Windows (experimental)

Install Node.js, Python 3.13 and Windows OpenSSH Client. Open PowerShell and install the npm package. WSL is optional.

```powershell
npm.cmd install -g @chentong98/cogpu
cogpu.cmd setup
cogpu.cmd doctor
cogpu.cmd login
cogpu.cmd --status
```

A missing Colab CLI or chat tool blocks allocation. Setup asks before each install. Doctor checks local tools. Login checks usage through Google authorization. See the [Windows guide](docs/en/getting-started.md#windows). The following installation steps are for macOS and Linux.

### macOS and Linux · Install with npm

Install the public npm package with Node.js and npm. The command is `cogpu`.

```sh
npm install -g @chentong98/cogpu
cogpu --version
cogpu --help
```

To install the development version directly from GitHub instead, use `npm install -g github:zhentong98/cogpu`. Both methods install the launcher and its Python modules. You still need the Colab CLI, a chat tool and Python 3.12+. No GPU is requested at install time. If you already installed from source, use `type -a cogpu` to check which copy your shell finds first.

### macOS and Linux · Install from source

Keep the checkout in place. The launcher in `~/bin` points to it.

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

### Personal defaults

Run `cogpu settings` to choose a model, context size, permission mode and GPU wait limit without starting a GPU. Press **S** to save, **Q** to discard or **R** then **S** to reset. Run `cogpu config` to see the saved values.

| Setting | Fresh install | One chat only |
| --- | --- | --- |
| Model | Normal (vLLM) | `--atomic`, `--normal` or `--model OWNER/NAME` |
| Context | Auto | `--context 128k` with AtomicChat on A100 |
| YOLO | Off | `--bypass` or `--safe` |
| GPU wait limit | 60 minutes when waiting | `--wait 90` |

> [!WARNING]
> YOLO lets the chat tool run commands and change files on your computer without most prompts. Only use it in an isolated environment. See [settings and overrides](docs/en/usage.md#personal-defaults).

### First chat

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
| `cogpu --atomic` | AtomicChat community GGUF with llama.cpp and Repair-LoRA | 36.3 GB |
| `cogpu --model unsloth/Qwen3.8-27B-GGUF` | Qwen3.8 27B with llama.cpp | 17.5 GB |
| `cogpu --model google/gemma-4-26B-A4B-it-qat-q4_0-gguf` | Gemma 4 26B with llama.cpp | 15.6 GB |
| `cogpu --model ggml-org/gpt-oss-20b-GGUF` | gpt-oss 20B with llama.cpp | 12.1 GB |
| `cogpu --model OWNER/NAME` | Any other public GGUF model on Hugging Face with llama.cpp, untested | Shown by `cogpu check` |

**Other models** · Run `cogpu check unsloth/Qwen3.8-27B-GGUF` first. It shows the download size and whether the model should fit an A100 or L4, without requesting a GPU. It cannot tell whether the model chats or edits files well. See [other models](docs/en/usage.md#other-models).

**Images** · Use `cogpu --atomic` for screenshots. The default vLLM configuration is text-only. Images sent in a conversation reach the remote GPU.

A new A100 running AtomicChat defaults to **256K per chat** with two slots. Other configurations use 64K. See [context sizes and local defaults](docs/en/usage.md#model-and-context). To resume a conversation, return to its project directory and add `--resume` to the command for the model you want. Use `/rewind` to shorten an oversized conversation before retrying `/compact`. A single long tool result can still overflow the window.

## Common commands

| Command | Behavior |
| --- | --- |
| `cogpu` | Reuse the current GPU, or request an A100 and then an L4 |
| `cogpu --gpu` | List GPU options locally |
| `cogpu opencode`, `cogpu codex` | Chat in OpenCode or Codex instead of Claude Code |
| `cogpu web` | Open a local page to turn a GPU on or off, see costs and chat in OpenCode |
| `cogpu --wait` | Wait for an A100, up to 60 minutes by default |
| `cogpu --drive` | Opt into Google Drive caching on a new runtime |
| `cogpu config wait 90` | Save a 90-minute limit for future `--wait` requests |
| `cogpu --gpu L4 --wait` | Wait for an L4 while keeping an existing A100. Each GPU bills separately |
| `cogpu --monitor --gpu A100` | Show load and aggregate throughput |
| `cogpu --status` | List managed GPUs and account usage |
| `cogpu --stop --all` | Stop all managed runtimes, interrupting uploads and chats |

Multiple chats can share one model. To [change the model](docs/en/usage.md#change-the-model-on-the-same-gpu) without waiting for a GPU again, leave every chat and start cogpu with another model within 15 minutes. A different GPU can run a different model. Reserve the names `cogpu`, `cogpu-a100`, `cogpu-g4`, `cogpu-h100` and `cogpu-l4` for this tool. It manages and can terminate sessions with these names.

A100 and L4 have completed Claude Code conversations from macOS. OpenCode, Codex and the control page have run Qwen4 on an A100. The three other listed models have run on an L4 in all three tools. Changing the model twice on one GPU has worked on an L4. Linux and Windows are tested with stand-ins for Google and the GPU. G4, H100, simultaneous live GPUs and cross-runtime Drive restores still need validation. CI uses local fixtures and does not allocate GPUs.

## Documentation

| Getting started | Operations | Project |
| --- | --- | --- |
| [Installation](docs/en/getting-started.md) | [Hardware](docs/en/hardware.md) | [Architecture](docs/en/architecture.md) |
| [Commands](docs/en/usage.md) | [Measurements](docs/en/benchmarks.md) | [Security](SECURITY.md) |
| [License](LICENSE) | [Troubleshooting](docs/en/troubleshooting.md) | [Contributing](CONTRIBUTING.md) |

MIT covers the launcher. Models and hosted services have separate terms. No weights are bundled.
