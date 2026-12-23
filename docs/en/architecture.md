[Home](../../README.md) &nbsp; / &nbsp; 06 &nbsp; Architecture &nbsp; · &nbsp; [简体中文](../../docs/zh-CN/architecture.md)

# How a request travels

```mermaid
flowchart LR
  subgraph Client
    A[Claude Code, OpenCode or Codex] --> B[Local SSH port]
  end
  subgraph Colab
    C[Authenticated gateway] --> D[vLLM or llama.cpp]
    D --> E[NVIDIA GPU]
  end
  B -->|SSH via Colab CLI| C
```

## Runtime lifecycle

1. [Runtime selection](../../lib/runtimes.py) checks Colab assignments and local requests. A short lock protects registration. A second chat can reuse the model and SSH connection.
2. macOS, Linux and Windows share one [command line](../../lib/cli.py). It starts a background [GPU owner](../../lib/owner.py), which prepares files on a new VM. It checks the existing model before reusing an older VM. Each job publishes progress independently of the polling connection.
3. [SSH forwarding](../../lib/ssh_bridge.py) generates an ephemeral identity, binds a loopback port and checks the runtime identity on reconnect. The client verifies the model ID before opening the chat tool. During an established chat the bridge retries after 2, 4, 8, 16 and then 30 seconds, with no attempt limit. The delay resets after a minute of stable connectivity. Unknown identity only triggers further status checks. A confirmed missing or replaced VM or a failed host key check stops the bridge.
4. [Chat ownership](../../lib/chats.py) counts local clients per runtime. When the last client exits normally, a remote timer requests shutdown after the grace period. A verified reconnect cancels the timer. When a parked VM runs another model, the owner first cancels the timer and becomes responsible for releasing the GPU. Only then does the VM stop the old model server, delete its files and set up the new model as on a fresh VM.
5. A watchdog on the VM covers a computer that disappears without starting that timer. Progress polls, chat requests and a contact from the local owner every minute reset it. After 30 minutes without any of them it requests shutdown. Colab also [reclaims inactive machines](https://github.com/googlecolab/google-colab-cli/blob/main/docs/01_session_management.md) and can do so first. An open chat keeps its machine through the SSH connection. It leaves a VM in its grace period to the timer.

## Pinned components

| Build | Model snapshot | Runtime | Files |
| --- | --- | --- | --- |
| Default | [Qwen4 AWQ INT4](https://huggingface.co/Ar4ikov/Qwen4-35B-A3B-AWQ-INT4-W4A16-ASYM/tree/aa7f894d9af58db35e1a9ca69ffc715ebbce4ac2) | [vLLM build](https://github.com/vllm-project/vllm/tree/1b13e120aeebc21026c222cd832dc688e8282e9b) | 28 files, 45.5 GB |
| Optional | [AtomicChat GGUF](https://huggingface.co/AtomicChat/Qwen4-35B-A3B-Uncensored-GGUF/tree/dbc6fe05b1d4f517c2a7f166f092b7ff91c844fd) | [llama.cpp b13171](https://github.com/ggml-org/llama.cpp/releases/tag/b13171) | Two AD-IQ4_XS shards, Repair-LoRA and an F16 vision projector, 36.3 GB |

File sizes and hashes are checked during download and cache copies. The completion marker is written last. Model files are not distributed with this repository.

## Context negotiation

On A100 the AtomicChat server starts with two 262,144-token slots. If the load process exits early, it retries at 128K then 64K. The client reads the runtime's per-slot capacity and limits each session to the smaller of that value and the requested size. Unknown capacities fall back to 64K. vLLM stays at 64K.

## Client boundaries

The gateway allows model discovery, messages, responses for Codex, token counting and read-only status routes. It requires a random session header. Agent configuration only applies to child processes. Interrupted requests are not automatically replayed. Keep the checkout, runtime and local plugins trusted.

---

[← Troubleshooting](../../docs/en/troubleshooting.md) &nbsp; · &nbsp; [Security →](../../SECURITY.md)
