<div align="center">

<img src="https://raw.githubusercontent.com/zhentong98/cogpu/main/docs/assets/cogpu.svg" width="76" alt="">

# cogpu

**Turn on a Google Colab GPU with one switch, then chat and code with Qwen4 and other open models on your own computer. No local GPU required.**

[![npm](https://img.shields.io/npm/v/%40chentong98%2Fcogpu?color=cb3837)](https://www.npmjs.com/package/@chentong98/cogpu) &nbsp; [![CI](https://github.com/zhentong98/cogpu/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/zhentong98/cogpu/actions/workflows/test.yml) &nbsp; [![MIT](https://img.shields.io/badge/license-MIT-2563eb)](LICENSE) &nbsp; ![Windows](https://img.shields.io/badge/Windows-experimental-0078d4) &nbsp; ![macOS](https://img.shields.io/badge/macOS-supported-555) &nbsp; ![Linux](https://img.shields.io/badge/Linux-supported-555)

[Website](https://cogpu.ctlstudio.dev/) · [Quick start](#quick-start) · [What it costs](#what-it-costs) · [In the terminal](#in-the-terminal) · [Documentation](#documentation) · [简体中文](README.zh-CN.md)

<img src="https://raw.githubusercontent.com/zhentong98/cogpu/main/docs/assets/preview.gif" width="800" alt="The control page. cogpu web opens it, one click turns on an A100, the model downloads, a chat opens in OpenCode, and one click turns the GPU off">

Recorded with a stand-in GPU, with the waiting cut short. A real start usually takes 10 to 20 minutes.

</div>

cogpu rents a GPU from your own Google Colab account, starts an open model on it and connects it to a chat on your computer. Use the page above, or stay in the terminal with Claude Code, OpenCode or Codex. Everything is in English or Chinese, whichever you choose. This is an independent project, not a Google product.

## Before you start

- **A paid Colab plan with compute units.** [Buy units or see prices](https://colab.research.google.com/signup). Google restricts remote control on [free runtimes](https://research.google.com/colaboratory/faq.html).
- **If you have never used Colab**, open [colab.research.google.com](https://colab.research.google.com) once and accept its terms. Until then Google never gives you a GPU.
- **[Node.js](https://nodejs.org) and [Python](https://www.python.org/downloads/)** 3.9 or later. Windows needs Python 3.13.

## Quick start

```sh
npm install -g @chentong98/cogpu
cogpu setup
cogpu web
```

1. `cogpu setup` installs what is missing, asks before each step and signs you in to Google.
2. `cogpu web` opens the page in your browser. Run it in the folder that you want to work in, and keep the terminal open.
3. Pick a GPU and press **Turn on**. A100 and L4 run the larger models but are often taken. A T4 is usually available and runs the smaller gpt-oss 20B. When it is ready, press **Start chatting**.
4. Press **Turn off** when you are done.

None of these commands rents a GPU. Only **Turn on** does. If the installation fails or a command is not found, see [installation](docs/en/getting-started.md).

**Windows** support is experimental, and Google does not officially support its Colab CLI there. In PowerShell, write `npm.cmd` and `cogpu.cmd` instead of `npm` and `cogpu`. WSL is optional. See the [Windows guide](docs/en/getting-started.md#windows).

## What it costs

> [!WARNING]
> **Billing starts when you get a GPU.** Setup, download and idle time count too. An A100 used about 9.6 units per hour, an L4 about 2.7 and a T4 about 1.3 when we measured them.

The page shows your balance, the hourly rate and how long the balance lasts. It turns the GPU off after 30 minutes without a chat. If you close the terminal, the GPU stays on for 15 more minutes, or up to 40 while it saves to Google Drive.

cogpu cannot guarantee shutdown after a network failure. Check with `cogpu status`, or look at your sessions in Colab.

Your messages, and the files that the chat tool reads, go to the GPU that you rent from Google. Do not use a project whose contents must stay on your computer. See [security](SECURITY.md).

## In the terminal

`cogpu` alone chats in [Claude Code](https://code.claude.com/docs/en/setup). It reuses your GPU, or requests an A100 and then an L4. It never requests a T4 by itself, and reuses one only for the model that it runs.

```sh
cogpu --wait
```

Enter `/exit` to leave. The GPU stays on for 15 minutes in case you come back. To turn it off at once, run `cogpu --stop`, then check with `cogpu status`.

| Command | What it does |
| --- | --- |
| `cogpu opencode`, `cogpu codex` | Chat in [OpenCode](https://opencode.ai/docs) or [Codex](https://developers.openai.com/codex/cli) instead |
| `cogpu --wait` | Wait for an A100 or L4, whichever is free first, up to 60 minutes by default |
| `cogpu --gpu T4` | Get a T4 with gpt-oss 20B, when the larger GPUs are taken |
| `cogpu --gpu L4 --wait` | Wait only for an L4. An A100 that is already on stays on, and each GPU bills separately |
| `cogpu --resume` | Continue an earlier conversation in the same folder |
| `cogpu status` | Show your GPUs and account usage |
| `cogpu --monitor` | Show load and speed |
| `cogpu --stop --all` | Turn off every cogpu GPU, ending uploads and chats |
| `cogpu settings` | Choose the default model, context, permissions, waiting limit and language |
| `cogpu config language zh` | Switch the terminal and the page to Chinese |
| `cogpu --help` | List every option |

Several chats can share one GPU and model. Options, Google Drive caching and permissions are in [commands and costs](docs/en/usage.md).

> [!WARNING]
> With YOLO on, the chat tool runs commands and changes files on your computer without most prompts. It is off by default. Only use it in an isolated environment.

## Choose a model

| Command | Runtime | Download |
| --- | --- | --- |
| `cogpu` or `cogpu --normal` | Qwen4 35B-A3B community AWQ build with vLLM | 45.5 GB |
| `cogpu --atomic` | AtomicChat community GGUF with llama.cpp and Repair-LoRA | 36.3 GB |
| `cogpu --model unsloth/Qwen3.8-27B-GGUF` | Qwen3.8 27B with llama.cpp | 17.5 GB |
| `cogpu --model google/gemma-4-26B-A4B-it-qat-q4_0-gguf` | Gemma 4 26B with llama.cpp | 15.6 GB |
| `cogpu --model ggml-org/gpt-oss-20b-GGUF` | gpt-oss 20B with llama.cpp | 12.1 GB |
| `cogpu --model OWNER/NAME` | Any other public GGUF model on Hugging Face with llama.cpp, untested | Shown by `cogpu check` |

**Other models** · Run `cogpu check unsloth/Qwen3.8-27B-GGUF` first. It shows the download size and whether the model should fit an A100, L4 or T4, without requesting a GPU. It cannot tell whether the model chats or edits files well. See [other models](docs/en/usage.md#other-models).

**Images** · Use `cogpu --atomic` for screenshots. The default vLLM configuration is text-only. Images sent in a conversation reach the remote GPU.

A new A100 running AtomicChat defaults to **256K per chat** with two slots. Other configurations use 64K. See [context sizes and local defaults](docs/en/usage.md#model-and-context). To resume a conversation, return to its project directory and add `--resume` to the command for the model you want. Use `/rewind` to shorten an oversized conversation before retrying `/compact`. A single long tool result can still overflow the window.

To [change the model](docs/en/usage.md#change-the-model-on-the-same-gpu) without waiting for a GPU again, leave every chat and start cogpu with another model within 15 minutes.

## What has been tested

A100 and L4 have completed Claude Code conversations from macOS. OpenCode, Codex and the control page have run Qwen4 on an A100. The three other listed models have run on an L4 in all three tools. gpt-oss 20B has also run on a T4 in all three tools. Changing the model twice on one GPU has worked on an L4. Linux and Windows are tested with stand-ins for Google and the GPU. G4, H100, simultaneous live GPUs and cross-runtime Drive restores still need validation. CI uses local fixtures and does not allocate GPUs.

Keep the session names `cogpu`, `cogpu-a100`, `cogpu-g4`, `cogpu-h100`, `cogpu-l4` and `cogpu-t4` for this tool. It manages and can terminate sessions with these names.

## Documentation

| Getting started | Operations | Project |
| --- | --- | --- |
| [Installation](docs/en/getting-started.md) | [Hardware](docs/en/hardware.md) | [Architecture](docs/en/architecture.md) |
| [Commands](docs/en/usage.md) | [Measurements](docs/en/benchmarks.md) | [Security](SECURITY.md) |
| [License](LICENSE) | [Troubleshooting](docs/en/troubleshooting.md) | [Contributing](CONTRIBUTING.md) |

MIT covers the launcher. Models and hosted services have separate terms. No weights are bundled.
