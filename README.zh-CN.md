<div align="center">

<img src="https://raw.githubusercontent.com/zhentong98/cogpu/main/docs/assets/cogpu.svg" width="76" alt="">

# cogpu

**本机用 Claude Code、OpenCode 或 Codex，Google Colab 跑 Qwen4 等开源模型。电脑无需独立显卡。**

[![npm](https://img.shields.io/npm/v/%40chentong98%2Fcogpu?color=cb3837)](https://www.npmjs.com/package/@chentong98/cogpu) &nbsp; [![CI](https://github.com/zhentong98/cogpu/actions/workflows/test.yml/badge.svg?branch=main)](https://github.com/zhentong98/cogpu/actions/workflows/test.yml) &nbsp; [![MIT](https://img.shields.io/badge/license-MIT-2563eb)](LICENSE) &nbsp; ![Windows](https://img.shields.io/badge/Windows-experimental-0078d4) &nbsp; ![macOS](https://img.shields.io/badge/macOS-supported-555) &nbsp; ![Linux](https://img.shields.io/badge/Linux-supported-555)

[快速开始](#快速开始) · [显卡选择](docs/zh-CN/hardware.md) · [文档导航](#文档导航) · [English](README.md)

需要符合条件的付费 Colab 方案和可用计算单位。下方演示的两条命令只检查本机环境并列出支持的显卡，不申请 GPU。

<img src="https://raw.githubusercontent.com/zhentong98/cogpu/main/docs/assets/preview.gif" width="800" alt="本地命令演示，cogpu doctor 检查依赖，cogpu --gpu 列出显卡选项">

</div>

**macOS · Linux · Windows 原生实验版** · 安装后，在项目目录运行 `cogpu`。聊天工具在本机工作，提示词、工具定义和它读取的项目内容可能通过 SSH 发往 Colab。

> [!WARNING]
> **拿到显卡就开始计费。** 安装、下载和空闲时间也会消耗计算单位。免费 Colab 对远程控制有限制，使用前请查看 [Google 的使用限制](https://research.google.com/colaboratory/faq.html)并核对付费方案和余额。

## 快速开始

macOS 和 Linux 用户请准备好 [Colab CLI](https://github.com/googlecolab/google-colab-cli)、[Claude Code](https://code.claude.com/docs/en/setup)、[OpenCode](https://opencode.ai/docs) 或 [Codex](https://developers.openai.com/codex/cli) 其中一个、Git、Python 3.12 以上版本、Bash 和 OpenSSH。下面的命令只安装启动器和检查账号，不申请显卡。

### Windows 原生安装（实验版）

无需 WSL。准备好 Node.js、Python 3.13 和 Windows OpenSSH 客户端。在 PowerShell 运行以下命令即可安装原生 Windows 版。

```powershell
npm.cmd install -g @chentong98/cogpu
cogpu.cmd setup
cogpu.cmd doctor
cogpu.cmd login
cogpu.cmd --status
```

缺少 Colab CLI 或聊天工具时，聊天会在申请 GPU 之前停止。setup 会逐项询问是否安装，doctor 只检查本机。login 通过 Google 授权查询用量。详见 [Windows 指南](docs/zh-CN/getting-started.md#windows)。下方安装步骤适用于 macOS 和 Linux。

### macOS 和 Linux · 用 npm 安装

安装 Node.js 和 npm 后，运行以下命令。安装后的命令名仍是 `cogpu`。

```sh
npm install -g @chentong98/cogpu
cogpu --version
cogpu --help
```

也可改用 `npm install -g github:zhentong98/cogpu` 安装 GitHub 上的开发版。两种方式都会安装启动器和配套的 Python 模块。仍需自行安装 Colab CLI、聊天工具和 Python 3.12 以上版本。安装过程不申请显卡。已经用源码安装的用户可用 `type -a cogpu` 检查终端优先使用哪个版本。

### macOS 和 Linux · 从源码安装

```sh
git clone https://github.com/zhentong98/cogpu.git
cd cogpu
./install.sh
export PATH="$HOME/bin:$PATH"
cogpu --help
colab usage
cogpu --status
```

### 个人设置

运行 `cogpu settings`，输入数字选择要修改的项目。按 **S** 保存，**Q** 放弃，**R** 后按 **S** 恢复默认。只想查看设置可运行 `cogpu config`。这些操作不会申请显卡。

| 设置 | 首次安装 | 只改本次聊天 |
| --- | --- | --- |
| 模型 | 普通版（vLLM） | `--atomic`、`--normal` 或 `--model 作者/模型` |
| 上下文 | 自动 | A100 上的 AtomicChat 可用 `--context 128k` |
| YOLO | 关闭 | `--bypass` 或 `--safe` |
| 等卡上限 | 启用等待后默认 60 分钟 | `--wait 90` |

> [!WARNING]
> YOLO 会跳过大部分权限确认，聊天工具可直接在本机执行命令和修改文件。仅在隔离环境中使用。详见[个人设置](docs/zh-CN/usage.md#个人设置)。

### 第一次聊天

建议先在空目录试用。下面这条命令会等待 A100，在新机器上直接下载模型，准备好后打开 Claude Code。

```sh
cd "$(mktemp -d)" && cogpu --gpu A100 --wait
```

在 Claude Code 输入 `/exit`，等断开提示。最后一个聊天退出后会保留显卡 15 分钟，若还在上传则最长计划保留 40 分钟。**不打算继续用时，在终端立即关机并核对状态。**

```sh
cogpu --stop --gpu A100
cogpu --status
```

## 模型选择

| 命令 | 模型和推理服务 | 新机器下载量 |
| --- | --- | ---: |
| `cogpu` 或 `cogpu --normal` | Qwen4 社区 AWQ 量化版，vLLM | 45.5 GB |
| `cogpu --atomic` | AtomicChat 社区 GGUF 修改版，llama.cpp | 36.3 GB |
| `cogpu --model unsloth/Qwen3.8-27B-GGUF` | Qwen3.8 27B，llama.cpp | 17.5 GB |
| `cogpu --model google/gemma-4-26B-A4B-it-qat-q4_0-gguf` | Gemma 4 26B，llama.cpp | 15.6 GB |
| `cogpu --model ggml-org/gpt-oss-20b-GGUF` | gpt-oss 20B，llama.cpp | 12.1 GB |
| `cogpu --model 作者/模型` | Hugging Face 上其他公开的 GGUF 模型，llama.cpp，未测试 | 用 `cogpu check` 查看 |

**其他模型** · 先运行 `cogpu check unsloth/Qwen3.8-27B-GGUF`，免费查看下载大小，以及 A100、L4 装不装得下。它不会申请显卡，也不能保证模型能正常聊天或改文件。详见[其他模型](docs/zh-CN/usage.md#其他模型)。

**图片识别** · 用 `cogpu --atomic` 发送截图，默认 vLLM 仅启用文字。图片会随请求传至云端。

新 A100 上的 AtomicChat 默认**每个聊天 256K，支持两路并发**，其他配置为 64K。可[设置本机默认模型和上下文](docs/zh-CN/usage.md#对话长度)。回到原项目目录，给对应命令加 `--resume` 可选择旧聊天。历史太长时先用 `/rewind` 回退对话，再试 `/compact`。

## 常用命令

| 想做什么 | 命令 |
| --- | --- |
| 继续用现有显卡，没有就先试 A100，再试 L4 | `cogpu` |
| 本地查看支持的显卡 | `cogpu --gpu` |
| 改用 OpenCode 或 Codex 聊天 | `cogpu opencode`、`cogpu codex` |
| 用网页开关显卡、看费用，在 OpenCode 里聊天 | `cogpu web` |
| 等待 A100，默认最多 60 分钟 | `cogpu --wait` |
| 在新机器上启用云盘缓存 | `cogpu --drive` |
| 保存以后等卡的上限为 90 分钟 | `cogpu config wait 90` |
| 保留 A100，另等一张 L4，分别计费 | `cogpu --gpu L4 --wait` |
| 查看 A100 负载 | `cogpu --monitor --gpu A100` |
| 看所有受管机器和账号用量 | `cogpu --status` |
| 关闭全部受管机器，中断上传和聊天 | `cogpu --stop --all` |

同一张卡可以开多个聊天，共用一个模型。想[换模型](docs/zh-CN/usage.md#在同一张卡上换模型)又不想重新等卡，就退出所有聊天，再在 15 分钟内用另一个模型启动 cogpu。不同卡可以跑不同模型。请将 `cogpu`、`cogpu-a100`、`cogpu-g4`、`cogpu-h100` 和 `cogpu-l4` 这些会话名留给启动器。

A100 和 L4 已在 macOS 上完成 Claude Code 对话。OpenCode、Codex 和控制网页已在 A100 上配合 Qwen4 实测。表中另外三个模型已在 L4 上用三种聊天工具实测。在同一张卡上连换两次模型也已在 L4 上测过。Linux 和 Windows 用模拟的 Google 和显卡测试。G4、H100、真实多卡并行和跨机器云盘恢复仍待验证。自动测试只用本地模拟环境，不申请 Colab 显卡。

## 文档导航

| 开始使用 | 性能与排错 | 项目维护 |
| --- | --- | --- |
| [安装与卸载](docs/zh-CN/getting-started.md) | [硬件选择](docs/zh-CN/hardware.md) | [工作原理](docs/zh-CN/architecture.md) |
| [命令与费用](docs/zh-CN/usage.md) | [实测数据](docs/zh-CN/benchmarks.md) | [隐私与安全](docs/zh-CN/security.md) |
| [许可证](LICENSE) | [故障排查](docs/zh-CN/troubleshooting.md) | [贡献指南](docs/zh-CN/contributing.md) |

启动器采用 MIT 许可证。第三方软件、模型和服务适用各自的条款，仓库不含模型权重。
