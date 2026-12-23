[首页](../../README.zh-CN.md) &nbsp; / &nbsp; 06 &nbsp; 工作原理 &nbsp; · &nbsp; [English](../../docs/en/architecture.md)

# 工作原理

## 请求走向

```mermaid
flowchart LR
  subgraph Client
    A[Claude Code、OpenCode 或 Codex] --> B[本机 SSH 端口]
  end
  subgraph Colab
    C[验证请求] --> D[vLLM 或 llama.cpp]
    D --> E[NVIDIA 显卡]
  end
  B -->|SSH 加密转发| C
```

客户端读写的仍是本机文件。模型需要的文本、工具定义和工具结果可随请求进入 Colab。Google Drive 用于保存模型文件，不负责传递对话。运行时不创建面向互联网的模型网址。

## 多台运行时

`lib/runtimes.py` 用 `colab sessions` 和本机正在等待的任务选择会话。自动分配沿用 `cogpu`，显式申请新卡使用 `cogpu-<小写型号>`。新会话在 `~/.local/share/cogpu/<会话名>/` 分开保存连接、计数和进度。全局锁只串行化选卡和登记，推理不持有该锁。批量停止逐台核对，不调用账号级的批量关机命令。

## 从命令到关机

1. macOS、Linux 和 Windows 共用[命令行入口](../../lib/cli.py)。它解析本地帮助、参数和停止指令，再启动后台的[显卡管理进程](../../lib/owner.py)，调用 Colab CLI 查找同名会话。拿到显卡后记录运行时标识。既有会话的内容和后台进程可能被复用。
2. 远端启动一个与查询连接分开的 Python 进程。每个任务有自己的临时目录，进度文件通过先写后替换发布。若启动回执丢失，重试会检查同一目录，避免再次下载。本机查询进度超时会核对原运行时，保留最近的显示。
3. 已有会话只核对运行中的模型，检查失败时不安装、不关机。AtomicChat 会话校验并解压 llama.cpp 的 CUDA 包。原版在 Colab 临时目录中用 uv 建立隔离环境，按锁定版本安装 vLLM。已有本机模型优先；否则默认直接下载，显式加 `--drive` 才检查云盘缓存。模型准备好后，启动推理服务和可选的后台上传。原版 A100 对单、双请求生成启用 CUDA Graph（`FULL_DECODE_ONLY`，捕获大小 1 和 2，编译模式 0），就绪时检查图捕获日志。原版 L4 启动时额外使用 `--cpu-offload-gb 5`。
4. [SSH 管理程序](../../lib/ssh_bridge.py) 生成一次性 Ed25519 密钥，请 Google Colab CLI 转发公钥，用 SSH 的 `-L` 把本机回环端口连接到远端回环端口。每轮启动有独立的主机记录，首次接受主机密钥，本轮重连检查是否变更。不读写个人 SSH 配置，不转发 SSH agent。
5. 本机通过 SSH 请求 `/v1/models`，核对服务确实列出目标模型。只有通过后才用临时进程环境启动聊天工具。该检查验证模型存在，不能替代实际对话验收。
6. SSH 子进程若意外退出，管理程序会核对原运行时标识，聊天期间按 2、4、8、16、30 秒的间隔重试，之后每 30 秒重试，不限制次数。转发就绪并稳定一分钟后重置间隔。暂时无法确认身份时只继续查询，确认原会话已关闭、更换或主机密钥不符时停止。初次启动仍有独立的等待上限。已经中断的对话不会由脚本重发。
7. 最后一个聊天窗口正常退出后断开本机转发，要求远端关闭临时 Python 服务并启动独立计时器。脚本收到确认后才保留显卡。再次进入时取消原计时器。15 分钟后若仍在保存，最多再等 25 分钟，随后调用 Colab 的 `runtime.unassign()`。无法确认计时器启动时走立即关机流程。
8. 电脑突然睡眠、断网或断电时，本机来不及启动上面的计时器，由远端的看门进程负责。查询进度、聊天请求，以及本机每分钟一次的联系都会让它重新计时。连续 30 分钟没有任何联系就请求关机。Colab 也会[收回闲置的机器](https://github.com/googlecolab/google-colab-cli/blob/main/docs/01_session_management.md)，可能比这更早。聊天窗口开着时，SSH 连接会让机器保持运行。已进入保留期的机器仍由原计时器处理。

安装器、显卡选择和参数示例见 [使用手册](usage.md)。远端关机请求失败时会重试，关机仍需以实际分配记录为准。

## 可选 AtomicChat（--atomic）

[AtomicChat 固定快照](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF/tree/dbc6fe05b1d4f517c2a7f166f092b7ff91c844fd) 使用 AD-IQ4_XS 两个 GGUF 分片、Repair-LoRA 和 F16 视觉组件，共 36,333,509,568 字节。四个文件和 [llama.cpp b13171](https://github.com/ggml-org/llama.cpp/releases/tag/b13171) 两个安装包都校验 SHA-256。服务别名为 `qwen4-atomic`。A100 默认两路 256K，加载进程提前退出时依次尝试 128K 和 64K。L4 为一路 64K，其他卡为两路 64K。思考预算由 llama-server 控制。

## 默认 vLLM（--normal）

| 项目 | 配置 |
| --- | --- |
| 客户端 | 本机上的 Claude Code、OpenCode 或 Codex，由 `lib/agents.py` 生成各自的临时设置 |
| 模型名称 | `qwen4:35b-a3b` 是本工具的服务别名，只支持文本 |
| 权重 | [Qwen4 35B-A3B AWQ INT4 社区量化快照](https://huggingface.co/Ar4ikov/Qwen4-35B-A3B-AWQ-INT4-W4A16-ASYM/tree/aa7f894d9af58db35e1a9ca69ffc715ebbce4ac2) |
| 推理环境 | [固定 vLLM 构建](https://github.com/vllm-project/vllm/tree/1b13e120aeebc21026c222cd832dc688e8282e9b)，Linux x86_64，NVIDIA GPU |
| 上下文 | 65,536 token，启用前缀缓存，A100 最多两条并发，其他卡一条，沿用兼容分词模板 |
| 推理策略 | 轻度思考 `low`，默认思考预算 1,024 token |
| 接口 | 允许读取模型列表、云盘状态，读取聚合负载，以及发送消息和计算输入长度 |

对普通生成请求，转发层保留系统提示、消息、工具和输出格式，移除冲突的思考强度设置。若请求的总输出上限不超过 1,024，则关闭思考以便给正文留空间。只做输入计数时不会额外添加生成预算。预算不保证模型每次都会思考，也不是响应时间限制。

## 模型文件

下载范围限定为 28 个指定文件，共 45,537,692,695 字节。大文件用 LFS SHA-256，小文件用 Git blob 标识。首次下载和跨机器复制时检查大小和摘要，最后才写入版本标记 `complete.txt`。不执行模型仓库的 Python 源文件。

新实例需要重新安装软件和编译 GPU 组件，Drive 只缓存模型。依赖版本、Colab 运行环境和显卡可用性仍可能变化。升级 vLLM 或模型时，需一并核对分词器、工具调用、思考策略、文件清单和缓存版本。

## 监控

`lib/metrics.py` 读取远端 `nvidia-smi`、Linux 的 CPU 和内存计数，以及推理服务回环端口的聚合指标。它只回传数值和 GPU 型号，不转发原始指标标签、对话或文件内容。启动器将采样模块写到本次远端任务目录，受同一临时请求头保护的 `GET /cc-monitor` 提供快照。

`lib/monitor.py` 先检查同名会话，按本机私有状态文件 `~/.local/share/cogpu/monitor` 定位已建立的转发，只向本机回环地址访问，不跟随重定向。没有转发时通过 `colab exec` 做有限时长的采样。Colab CLI 可能在执行历史保留采样代码和结果。监控不会创建 SSH 会话、调用分配或停止指令。不要分享临时目录或监控路径文件。

## 窗口和服务

`lib/chats.py` 利用本机文件锁协调并发启动。每个窗口登记自己的进程，独立启动本机的聊天工具。共享服务负责模型、转发和关闭计时。短时断连不自动重放对话。同一台机器的所有窗口离开后才进入保留期。已有旧版启动器只允许借用原有连接，无法改写旧进程的退出行为。

同一台 A100 上两条合成流式请求各生成 256 token，两条响应的生成区间重叠约 2 秒，同时处理的请求数峰值为 2。多个窗口的关闭顺序通过本机模拟验证。此前的单请求性能数据不代表双并发速度。

---

[← 故障排查](../../docs/zh-CN/troubleshooting.md) &nbsp; · &nbsp; [隐私与安全 →](../../docs/zh-CN/security.md)
