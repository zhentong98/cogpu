# cogpu

[English](README.md) · macOS 测试版，运行时提示以中文为主。

使用前请阅读 [Colab 资源限制](https://research.google.com/colaboratory/faq.html)。免费运行时限制远程控制，建议使用有剩余计算单位的付费方案。
**Co**lab + **GPU** · 在 Mac 终端启动远端模型。

在 Mac 上用 Claude Code 操作当前目录，通过 SSH 连接 Google Colab 上运行 Qwen4 的模型服务。日常使用的 `claude` 命令不需要改配置。

[GPU 和 TPU 规格表](docs/hardware.md) · [实测用时和费用](docs/benchmarks.md)

## 选版本和续聊

| 命令 | 版本 | 首次下载 |
| --- | --- | --- |
| `cogpu --atomic` | AtomicChat 社区修改版，llama.cpp，`qwen4-atomic` | 约 35.4 GB |
| `cogpu`（默认） | 原版路线，vLLM，`qwen4:35b-a3b`，使用社区 AWQ 量化 | 约 45.5 GB |

回到原项目目录，运行 `cogpu --resume` 或 `cogpu --atomic --resume` 选择历史记录。聊天记录来自本机，模型由本次命令选定。AtomicChat 的 Uncensored 名称不保证所有请求都会得到回答。

同一台机器一次只跑一个版本。选错版本时，启动器会保留现有服务和关机倒计时。确定要换版本时，等其他聊天和云盘保存结束后运行 `cogpu --stop`，再启动目标版本。重新申请可能要等卡。

## 保留 A100，另等一张 G4

保持 A100 窗口打开，在第二个终端运行 `cogpu --gpu G4 --wait`。新机器会直接下载模型。加上 `--drive` 才使用 Google Drive。能否同时拿到两张卡取决于账号和库存，两台机器分别计费。每台机器维护自己的聊天、SSH 和关机倒计时。

| 操作 | 命令 |
| --- | --- |
| 查看所有 cogpu 机器和账号用量 | `cogpu --status` |
| 查看 G4 负载 | `cogpu --monitor --gpu G4` |
| 仅关闭 G4 | `cogpu --stop --gpu G4` |
| 关闭所有 cogpu 机器，包括正在等卡的任务 | `cogpu --stop --all` |

同型号优先复用。多台时请指定型号，单独运行 `cogpu --stop` 不会关机。请把 `cogpu`、`cogpu-g4`、`cogpu-a100`、`cogpu-h100` 和 `cogpu-l4` 留给本工具。

## 已安装？先试这一条

在一个不含敏感文件的空目录里打开终端。下面的命令会等待高性能显卡并直接下载模型。

```sh
cogpu --wait
```

1. **等卡**。按 G4、A100 的顺序尝试，最多等约 30 分钟。想只试 L4，用 `cogpu --gpu L4`。
2. **等模型就绪**。新机器默认下载约 45.5 GB，检查文件并启动模型。看到 Claude Code 的输入框后，输入「你好」。拿到卡后，准备和空闲时间都会消耗计算单位。
3. **结束测试**。在 Claude Code 输入 `/exit`，等终端显示「已断开连接」。15 分钟内可重新连接。若不打算继续用，回到终端执行：

```sh
cogpu --stop
cogpu --status
```

`off` 表示没找到匹配的 cogpu 会话。再看 `Active assignments` 和 `Usage rate`，确认账号还有没有其他机器在计费。

## Colab 上有哪些显卡？

**想用 Claude Code，先试 A100。想省计算单位，可选 L4。** 使用 `--normal` 时，新启动的 A100 模型服务默认启用 CUDA Graph 加速逐个生成 token。只想用这张卡可运行 `cogpu --gpu A100 --wait`。 运行 `cogpu --gpu` 只看选项，不会申请显卡。下表列的是参考规格，网页能选择某个型号，不代表当时有空卡。

| Colab 选项 | 厂商与架构 | 单卡显存 | 显存带宽 | 当前 cogpu 的情况 |
| --- | --- | --- | ---: | --- |
| A100 | NVIDIA Ampere | 40 GB HBM2 | 约 1,600 GB/s | 40 GB 版跑通过 Claude Code |
| L4 | NVIDIA Ada Lovelace | 24 GB GDDR6 | 300 GB/s | 原版直接推理通过，借用 5 GiB 系统内存 |
| G4 | NVIDIA RTX PRO 6000 Blackwell | 96 GB GDDR7 | 1,597 GB/s | 可申请，未分到目标卡 |
| H100 | NVIDIA Hopper | 80 GB HBM3 | 3,350 GB/s | 可申请，取决于账号权限与配额 |
| T4 | NVIDIA Turing | 16 GB GDDR6 | 320 GB/s | 启动器暂未开放 |

Colab 也提供 **Google 自研的 TPU**。界面中的 `v5e-1` 和 `v6e-1` 分别是单芯片 16 GiB 和 32 GiB 的 TPU。当前 cogpu 用 NVIDIA CUDA 运行模型，暂不支持 TPU 或纯 CPU。**High RAM 增加的是系统内存，不会把 T4 变成显存更大的显卡。**

[完整规格、数据来源和选卡方法](docs/hardware.md) · [历史费率与测试结果](docs/benchmarks.md)

## 我应该用哪条命令？

| 目的 | 命令 |
| --- | --- |
| 查看支持的显卡，不申请显卡 | `cogpu --gpu` |
| 查看帮助，不申请显卡 | `cogpu --help` |
| 自动选卡，新机器直接下载 | `cogpu` |
| 自动选卡，使用 Google Drive 缓存 | `cogpu --drive` |
| 等 G4 或 A100，启用云盘缓存 | `cogpu --wait --drive` |
| 只等 A100，使用临时磁盘 | `cogpu --gpu A100 --wait` |
| 只试 L4，使用临时磁盘 | `cogpu --gpu L4` |
| 另开一个聊天，共用当前显卡 | `cogpu` |
| 另开终端实时看负载和生成速度 | `cogpu --monitor` |
| 看一次负载后退出 | `cogpu --monitor --once` |
| 查看显卡、余额和费率 | `cogpu --status` |
| 只有一台时释放，可能中断保存 | `cogpu --stop` |

**默认不连接 Google Drive。** 新机器从 Hugging Face 下载到 Colab 临时磁盘。加 `--drive` 才会尝试恢复或保存云盘缓存。旧命令中的 `--no-drive` 仍有效。重连已有服务不会改变它的缓存设置。

## 第一次安装

需要 macOS、zsh、Bash、Python 3、curl、OpenSSH、[Google Colab CLI](https://github.com/googlecolab/google-colab-cli) 和 [Claude Code](https://code.claude.com/docs/en/overview)。在仓库根目录执行：

```sh
colab usage
git clone https://github.com/zhentong98/cogpu.git
cd cogpu
./install.sh
export PATH="$HOME/bin:$PATH"
cogpu --help
cogpu --status
```

首次授权由你在 Google 页面完成。安装器只在 zsh 启动文件中补充 PATH 检查。仓库移动后重跑安装器。外接盘未连接时，启动器会显示找不到的路径。

## 使用边界

- 两个版本都使用文本模式。上下文 65,536，轻度思考，通常最多 1,024 个思考 token。暂未开放 T4。L4 会借用部分系统内存。
- 使用第三方模型时，有些 claude.ai 连接器和 Advisor 可能不可用。客户端显示的上下文估算可能高于实际容量。
- 这是个人实验工具。提示词、工具定义、项目指令和 Claude 读取的内容可能经 SSH 发到 Colab。即使只说「你好」，请求也可能带有上下文。请先阅读 [隐私与安全说明](SECURITY.md)。
- 请把 `cogpu` 这个会话名留给脚本。另开终端运行 `cogpu` 可启动独立聊天。最后一个窗口退出后仍会计费 15 分钟，若云盘还在保存，最长计划保留到退出后 40 分钟。异常断网时请自行核对关机状态。

## 文档

| 我想了解 | 去哪里看 |
| --- | --- |
| 安装、登录、首次测试、移动和卸载 | [上手指南](docs/getting-started.md) |
| 参数、显卡选择、云盘路径、计算单位和退出 | [使用手册](docs/usage.md) |
| 拿不到卡、授权、进度不动、回答超时 | [故障排查](docs/troubleshooting.md) |
| 哪些卡真的跑过、首次等多久、速度怎么比 | [实测记录](docs/benchmarks.md) |
| 请求如何转发、版本锁定、缓存和关机机制 | [实现说明](docs/architecture.md) |
| 敏感数据、日志与问题反馈 | [安全说明](SECURITY.md) |
| 本地验证、修改代码、将来公开前的检查 | [维护指南](CONTRIBUTING.md) |

本仓库代码采用 [MIT 许可证](LICENSE)。第三方模型、软件与服务分别遵循各自的许可和使用条款。
