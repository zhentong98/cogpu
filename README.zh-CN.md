<div align="center">

<img src="https://raw.githubusercontent.com/zhentong98/cogpu/main/docs/assets/cogpu.svg" width="76" alt="">

# cogpu

**按一个开关，租用 Google Colab 的显卡，在自己电脑上用 Qwen4 等开源模型聊天、写代码。不需要自己的显卡。**

[![npm](https://img.shields.io/npm/v/%40chentong98%2Fcogpu?color=cb3837)](https://www.npmjs.com/package/@chentong98/cogpu) &nbsp; [![CI](https://github.com/zhentong98/cogpu/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/zhentong98/cogpu/actions/workflows/test.yml) &nbsp; [![MIT](https://img.shields.io/badge/license-MIT-2563eb)](LICENSE) &nbsp; ![Windows](https://img.shields.io/badge/Windows-experimental-0078d4) &nbsp; ![macOS](https://img.shields.io/badge/macOS-supported-555) &nbsp; ![Linux](https://img.shields.io/badge/Linux-supported-555)

[网站](https://cogpu.ctlstudio.dev/zh/) · [快速开始](#快速开始) · [费用](#费用) · [在终端里用](#在终端里用) · [文档导航](#文档导航) · [English](README.md)

<img src="https://raw.githubusercontent.com/zhentong98/cogpu/main/docs/assets/preview.zh-CN.gif" width="800" alt="控制网页演示。cogpu web 打开网页，按一下开 A100，下载模型，在 OpenCode 里聊天，再按一下关机">

演示用模拟显卡录制，等待时间已剪短。真实开机通常要 10 到 20 分钟。

</div>

cogpu 从你自己的 Google Colab 账号租一张显卡，在上面运行开源模型，再连到你电脑上的聊天工具。可以用上面的网页，也可以留在终端里用 Claude Code、OpenCode 或 Codex。网页和终端都能选中文或英文。这是独立项目，不是 Google 的产品。

## 开始之前

- **付费的 Colab 方案和计算单位。** [购买或查看价格](https://colab.research.google.com/signup)。Google 对[免费版](https://research.google.com/colaboratory/faq.html)的远程控制有限制。
- **从没用过 Colab 的账号**，请先打开一次 [colab.research.google.com](https://colab.research.google.com) 并接受条款，否则会一直等不到显卡。
- **[Node.js](https://nodejs.org) 和 [Python](https://www.python.org/downloads/)** 3.9 以上版本。Windows 需要 Python 3.13。

## 快速开始

```sh
npm install -g @chentong98/cogpu
cogpu setup
cogpu web
```

1. `cogpu setup` 安装缺少的工具，每一步都会先问你，最后登录 Google。
2. `cogpu web` 在浏览器打开控制网页。请在要处理的文件夹里运行它，并保持终端窗口打开。
3. 选一张显卡，按**开机**。A100 和 L4 能跑大一些的模型，但经常没有空位。T4 通常容易拿到，跑的是较小的 gpt-oss 20B。准备好后按**开始聊天**。
4. 用完按**关机**。

这些命令都不会租显卡，只有按**开机**才会。安装失败或找不到命令时，见[安装指南](docs/zh-CN/getting-started.md)。

**Windows** 是实验版，Google 官方也没有支持在 Windows 上使用它的 Colab 命令行工具。在 PowerShell 里请把 `npm` 和 `cogpu` 写成 `npm.cmd` 和 `cogpu.cmd`。不需要 WSL。详见 [Windows 指南](docs/zh-CN/getting-started.md#windows)。

## 费用

> [!WARNING]
> **拿到显卡就开始计费。** 安装、下载和空闲时间也算。我们实测 A100 每小时约 9.6 单位，L4 约 2.7 单位，T4 约 1.3 单位。

网页会显示余额、每小时费用，以及照这样还能用多久。30 分钟没有聊天会自动关机。如果直接关掉终端，显卡会再开 15 分钟，正在存到 Google 云盘时最多 40 分钟。

网络中断时，cogpu 不能保证一定关机。请用 `cogpu status` 核对，或到 Colab 查看会话。

你发的消息，以及聊天工具读取的文件，都会传到你从 Google 租的显卡上。内容不能离开电脑的项目请不要使用。详见[隐私与安全](docs/zh-CN/security.md)。

## 在终端里用

只输入 `cogpu` 会用 [Claude Code](https://code.claude.com/docs/en/setup) 聊天。有开着的显卡就继续用，没有就先申请 A100，再申请 L4，不会自动申请 T4。已经开着的 T4 只在模型相同时才会继续用。

```sh
cogpu --wait
```

输入 `/exit` 退出。显卡会再开 15 分钟，方便你回来继续。要马上关机，运行 `cogpu --stop`，再用 `cogpu status` 核对。

| 命令 | 作用 |
| --- | --- |
| `cogpu opencode`、`cogpu codex` | 改用 [OpenCode](https://opencode.ai/docs) 或 [Codex](https://developers.openai.com/codex/cli) 聊天 |
| `cogpu --wait` | 等 A100 或 L4，谁先有就用谁，默认最多 60 分钟 |
| `cogpu --gpu T4` | 大卡没有空位时，用 T4 跑 gpt-oss 20B |
| `cogpu --gpu L4 --wait` | 只等 L4。已经开着的 A100 会保留，两张分别计费 |
| `cogpu --resume` | 在同一个文件夹继续以前的对话 |
| `cogpu status` | 查看开着的显卡和账号用量 |
| `cogpu --monitor` | 查看负载和速度 |
| `cogpu --stop --all` | 关掉所有 cogpu 的显卡，会中断上传和聊天 |
| `cogpu settings` | 选择默认模型、上下文、权限、等卡上限和语言 |
| `cogpu config language en` | 把终端和网页都换成英文 |
| `cogpu --help` | 列出全部选项 |

同一张显卡可以开多个聊天，共用一个模型。全部选项、云盘缓存和权限见[命令与费用](docs/zh-CN/usage.md)。

> [!WARNING]
> 开启 YOLO 后，聊天工具会跳过大部分确认，直接在你的电脑上运行命令和改文件。默认关闭。仅在隔离环境中使用。

## 模型选择

| 命令 | 模型和推理服务 | 新机器下载量 |
| --- | --- | ---: |
| `cogpu` 或 `cogpu --normal` | Qwen4 社区 AWQ 量化版，vLLM | 45.5 GB |
| `cogpu --atomic` | AtomicChat 社区 GGUF 修改版，llama.cpp | 36.3 GB |
| `cogpu --model unsloth/Qwen3.8-27B-GGUF` | Qwen3.8 27B，llama.cpp | 17.5 GB |
| `cogpu --model google/gemma-4-26B-A4B-it-qat-q4_0-gguf` | Gemma 4 26B，llama.cpp | 15.6 GB |
| `cogpu --model ggml-org/gpt-oss-20b-GGUF` | gpt-oss 20B，llama.cpp | 12.1 GB |
| `cogpu --model 作者/模型` | Hugging Face 上其他公开的 GGUF 模型，llama.cpp，未测试 | 用 `cogpu check` 查看 |

**其他模型** · 先运行 `cogpu check unsloth/Qwen3.8-27B-GGUF`，免费查看下载大小，以及 A100、L4、T4 装不装得下。它不会申请显卡，也不能保证模型能正常聊天或改文件。详见[其他模型](docs/zh-CN/usage.md#其他模型)。

**图片识别** · 用 `cogpu --atomic` 发送截图，默认 vLLM 仅启用文字。图片会随请求传至云端。

新 A100 上的 AtomicChat 默认**每个聊天 256K，支持两路并发**，其他配置为 64K。可[设置本机默认模型和上下文](docs/zh-CN/usage.md#对话长度)。回到原项目目录，给对应命令加 `--resume` 可选择旧聊天。历史太长时先用 `/rewind` 回退对话，再试 `/compact`。

想[换模型](docs/zh-CN/usage.md#在同一张卡上换模型)又不想重新等卡，就退出所有聊天，再在 15 分钟内用另一个模型启动 cogpu。

## 测试情况

A100 和 L4 已在 macOS 上完成 Claude Code 对话。OpenCode、Codex 和控制网页已在 A100 上配合 Qwen4 实测。表中另外三个模型已在 L4 上用三种聊天工具实测。gpt-oss 20B 也已在 T4 上用三种工具实测。在同一张卡上连换两次模型也已在 L4 上测过。Linux 和 Windows 用模拟的 Google 和显卡测试。G4、H100、真实多卡并行和跨机器云盘恢复仍待验证。自动测试只用本地模拟环境，不申请 Colab 显卡。

请把 `cogpu`、`cogpu-a100`、`cogpu-g4`、`cogpu-h100`、`cogpu-l4` 和 `cogpu-t4` 这些会话名留给本工具。它会管理使用这些名称的会话，也可能把它们关掉。

## 文档导航

| 开始使用 | 性能与排错 | 项目维护 |
| --- | --- | --- |
| [安装与卸载](docs/zh-CN/getting-started.md) | [硬件选择](docs/zh-CN/hardware.md) | [工作原理](docs/zh-CN/architecture.md) |
| [命令与费用](docs/zh-CN/usage.md) | [实测数据](docs/zh-CN/benchmarks.md) | [隐私与安全](docs/zh-CN/security.md) |
| [许可证](LICENSE) | [故障排查](docs/zh-CN/troubleshooting.md) | [贡献指南](docs/zh-CN/contributing.md) |

启动器采用 MIT 许可证。第三方软件、模型和服务适用各自的条款，仓库不含模型权重。
