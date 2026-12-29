[Home](../../README.md) &nbsp; / &nbsp; 04 &nbsp; Measurements &nbsp; · &nbsp; [简体中文](../../docs/zh-CN/benchmarks.md)

# Performance notes

These are individual observations from December 12, 23 and 29, 2026. Prices and availability vary. Use `colab usage` for current account details.

## Time to an answer

| Environment | Workload | Observed result |
| --- | --- | --- |
| A100 40 GB | Cold launch and greeting | 24m 43s to launch including about 11m waiting, then about 8s to answer |
| A100 40 GB | Warm request with 15,292 input tokens and 12 tools | First text at 2.82s, complete at 3.79s |
| L4 | Cold launch and greeting in Claude Code | 38m in total, including about 21m waiting for a card |
| L4 | Change from gpt-oss 20B to Qwen4 with vLLM, a 45.5 GB download | 15m 17s until ready |
| L4 | Change from Qwen4 to Gemma 4 26B, a 15.6 GB download | 2m 32s until ready |
| L4 | Direct vLLM request, 151 input tokens | 5.78s |
| L4 | Direct vLLM request, 15,152 synthetic input tokens | 26.11s |
| T4, 12.7 GB RAM | Cold launch of gpt-oss 20B, a 12.1 GB download | 8m 18s until ready |
| T4, 12.7 GB RAM | First answer, while llama.cpp compiles for the T4 | About 103s. cogpu now does this before the chat opens |
| T4, 12.7 GB RAM | gpt-oss 20B, 15,009 input tokens | 12.0s to read, then 50 to 57 tokens per second |

The A100, L4 and T4 rates observed were 9.59, 2.73 and 1.32 compute units per hour respectively. The workloads differ. The warm A100 sample did not emit reasoning. Historical measurements include an earlier transport. The current SSH path has separately completed A100 and L4 conversations.

## Decode speed on A100

Same A100-SXM4, AWQ weights and 65,536-token context. Each configuration ran one warm-up and three measured requests at temperature zero. Values are medians for 96 generated tokens.

| Mode | First chunk | Decode throughput | Total |
| --- | ---: | ---: | ---: |
| Eager | 0.277s | 8.66 tokens/s | 11.251s |
| CUDA Graph for decode | 0.162s | 137.83 tokens/s | 0.851s |

The test isolates decoding. It excludes installation, network latency and tool execution. It does not measure answer quality. The current A100 configuration captures sizes 1 and 2. Two 256-token synthetic responses overlapped for about two seconds.

## What remains unverified

G4 and H100 inference, simultaneous live GPU allocations and a real Drive restore across two fresh VMs still need validation. CI runs against local fixtures and does not consume Colab credit.

---

[← Hardware](../../docs/en/hardware.md) &nbsp; · &nbsp; [Troubleshooting →](../../docs/en/troubleshooting.md)
