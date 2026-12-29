[Home](../../README.md) &nbsp; / &nbsp; 03 &nbsp; Hardware &nbsp; · &nbsp; [简体中文](../../docs/zh-CN/hardware.md)

# GPU selection

**Start with A100.** It answers fastest of the three tested cards. L4 also completes chats for about 30% of the compute units per hour. It uses less GPU memory and offloads some work to system RAM. A T4 is usually easy to get and costs least, but it cannot hold Qwen4, so it runs the smaller gpt-oss 20B. The available choices change with account access and capacity.

| Colab option | Representative hardware | VRAM | Peak bandwidth | Evidence |
| --- | --- | ---: | ---: | --- |
| A100 | Ampere | 40 GB | 1,600 GB/s | Qwen4 with Claude Code, OpenCode and Codex |
| A100 | Ampere | 80 GB | 1,900 GB/s | Capacity cannot be selected separately |
| L4 | Ada Lovelace | 24 GB | 300 GB/s | Qwen4 with Claude Code and CPU offload. Three [other models](usage.md#other-models) with all three tools |
| G4 | RTX PRO 6000 Blackwell Server Edition | 96 GB | 1,597 GB/s | Inference unverified |
| H100 | Hopper | 80 GB | 3,350 GB/s | Inference unverified |
| T4 | Turing | 16 GB | 320 GB/s | gpt-oss 20B with all three tools, `cogpu --gpu T4`. Too small for Qwen4 |

These are reference specifications from [Google Cloud GPU documentation](https://docs.cloud.google.com/docs/compute-area/gpus) and [accelerator-optimized machines](https://docs.cloud.google.com/compute/docs/accelerator-optimized-machines). Actual Colab allocations vary. GPU memory bandwidth says nothing about Google Drive transfer speed.

## What about Google hardware?

| TPU | Memory per chip | Bandwidth | Peak BF16 |
| --- | ---: | ---: | ---: |
| [v5e-1](https://docs.cloud.google.com/tpu/docs/v5e) | 16 GiB | 819 GB/s | 197 TFLOPS |
| [v6e-1](https://docs.cloud.google.com/tpu/docs/v6e) | 32 GiB | 1,638 GB/s | 918 TFLOPS |

Google TPUs use a different runtime. This launcher requires NVIDIA CUDA. High RAM increases system memory only. Check the actual card with `cogpu --status` and the current load with `cogpu --monitor`.

---

[← Commands](../../docs/en/usage.md) &nbsp; · &nbsp; [Measurements →](../../docs/en/benchmarks.md)
