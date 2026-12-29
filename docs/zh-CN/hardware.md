[首页](../../README.zh-CN.md) &nbsp; / &nbsp; 03 &nbsp; 硬件选择 &nbsp; · &nbsp; [English](../../docs/en/hardware.md)

# Colab 硬件怎么选

## 三个容易混淆的选项

- **GPU** 是显卡。这份 Colab 菜单中的 G4、A100、H100、L4 和 T4 都使用 NVIDIA 硬件。G4 是 Google 的机器系列名，对应 NVIDIA RTX PRO 6000 Blackwell Server Edition。
- **TPU** 是 Google 自研、用于 AI 计算的专用芯片。Colab 支持申请 TPU，当前 cogpu 没有 TPU 推理环境。
- **High RAM** 是给整台机器增加系统内存。它可以帮助存放模型的一部分，但不会改变显卡型号、显存或硬件支持的数据类型。参见 [Colab 的内存说明](https://research.google.com/colaboratory/faq.html)。

例如，网页测试中普通 T4 的系统内存约为 12.7 GB，打开 High RAM 后约为 51 GB。两次仍是 T4。更大的系统内存无法解决原版 vLLM 配置对 BF16 的要求。

## NVIDIA GPU 规格

以下按 [Google Cloud GPU 对照表](https://docs.cloud.google.com/docs/compute-area/gpus) 和 [G4 机器规格](https://docs.cloud.google.com/compute/docs/accelerator-optimized-machines) 整理，核对日期为 2026-12-12。数字是整卡规格参考，Google Cloud 机器系列与 Colab 实际交付配置可能不同。显存带宽是显卡访问自己内存的速度，和 Google Drive 下载速度无关。

| 网页选项 | 代表硬件 | 架构 | 单卡显存 | 峰值显存带宽 | 适合当前项目的用法 |
| --- | --- | --- | --- | ---: | --- |
| A100 | A100 40 GB | Ampere | 40 GB HBM2 | 约 1,600 GB/s | 首选，`cogpu --gpu A100 --wait`。Qwen4 已用 Claude Code、OpenCode 和 Codex 实测 |
| A100 | A100 80 GB | Ampere | 80 GB HBM2e | 约 1,900 GB/s | 另一种硬件规格；命令无法指定容量，也未实测该版 |
| L4 | L4 | Ada Lovelace | 24 GB GDDR6 | 300 GB/s | 用量较低，`cogpu --gpu L4`。Qwen4 已用 Claude Code 实测，最多借用 5 GiB 系统内存。另外[三个模型](usage.md#其他模型)已用三种工具实测 |
| G4 | RTX PRO 6000 Server Edition | Blackwell | 96 GB GDDR7 | 1,597 GB/s | 显存较大，`cogpu --gpu G4 --wait`。尚无本项目推理结果 |
| H100 | H100 80 GB | Hopper | 80 GB HBM3 | 3,350 GB/s | `cogpu --gpu H100`。若网页灰显，检查账号权益和可选型号 |
| T4 | Tesla T4 | Turing | 16 GB GDDR6 | 320 GB/s | 通常容易拿到，`cogpu --gpu T4`。gpt-oss 20B 已用三种工具实测。装不下 Qwen4，原版推理组件也需要它没有的 BF16 |

单卡显存决定有多少数据能同时留在显卡上。实际可用容量还受驱动和运行环境影响，`nvidia-smi` 常以 MiB 显示。可选 AtomicChat 文件约 36.3 GB。以下实测指原版，模型文件约 45.5 GB，并非所有数据都常驻显存，因此 A100 40 GB 可以运行；L4 的配置还会把部分模型参数放到系统内存。带宽数字不能直接换算成回复速度。

## Google TPU 规格

| Colab 选项 | Google 芯片 | 芯片数 | 每芯片高带宽内存 | 内存带宽 | 峰值 BF16 算力 |
| --- | --- | ---: | ---: | ---: | ---: |
| v5e-1 | TPU v5e | 1 | 16 GiB | 819 GB/s | 197 TFLOPS |
| v6e-1 | TPU v6e（Trillium） | 1 | 32 GiB | 1,638 GB/s | 918 TFLOPS |

来源为 Google 的 [TPU 对照表](https://docs.cloud.google.com/docs/compute-area/tpus)、[v5e 规格](https://docs.cloud.google.com/tpu/docs/v5e) 和 [v6e 规格](https://docs.cloud.google.com/tpu/docs/v6e)。TFLOPS 衡量理论峰值运算能力，不能替代模型在具体软件环境里的实测。这里的 `-1` 表示单芯片。

Google 官方 [Colab CLI](https://github.com/googlecolab/google-colab-cli) 提供独立的 `--tpu` 参数。cogpu 使用 NVIDIA 的显卡检测、CUDA 软件包和特定量化权重，无法通过简单替换设备名来使用 TPU。不要把 `--tpu` 传给 cogpu，未识别选项可能被转交给聊天工具。

## 怎么确认实际拿到什么？

1. **只看支持列表**：`cogpu --gpu` 在本机返回静态说明。想看 Google CLI 本身支持什么，运行 `colab new --help`。
2. **查看真实分配**：`cogpu --status` 查看当前会话的 Hardware，`colab sessions` 查看账号的其他分配，`colab usage` 查看合计用量。
3. **网页确认**：看连接完成后右下角的实际型号。2026-12-12 网页实测，选择 A100 后分到普通 T4，选择 G4 后分到 T4 High RAM。不要仅凭申请时选择的按钮判断结果。
4. **需要精确显存时**：在已经连接的 GPU 笔记本代码单元里运行下面这行，只读查看型号、总显存和空闲显存。它不会把网页里的 GPU 自动交给 cogpu。

```python
!nvidia-smi --query-gpu=name,memory.total,memory.free --format=csv
```

切换显卡前，确认原会话有无未完成的对话或云盘保存。网页测试和终端任务可能同时计费，分别检查并释放自己打开的机器。

---

[← 命令与费用](../../docs/zh-CN/usage.md) &nbsp; · &nbsp; [实测数据 →](../../docs/zh-CN/benchmarks.md)
