[Home](../../README.md) &nbsp; / &nbsp; 02 &nbsp; Commands &nbsp; · &nbsp; [简体中文](../../docs/zh-CN/usage.md)

# Commands and billing

## Pick a session

| Goal | Command | What happens |
| --- | --- | --- |
| Explore safely | `cogpu --help` or `cogpu --gpu` | Local help only |
| Start or reconnect | `cogpu` | Prefer a matching model and reuse the current runtime |
| Choose a GPU | `cogpu --gpu A100` | Request this model of GPU if unavailable locally |
| Wait for capacity | `cogpu --wait` | Wait for an A100 or L4, whichever is free first, up to 60 minutes by default |
| Wait for one type | `cogpu --gpu L4 --wait` | Only request L4 |
| Start without a long wait | `cogpu --gpu T4` | A T4 is usually available. It runs gpt-oss 20B unless you pass `--model` |
| Use the alternative model | `cogpu --atomic` | Select AtomicChat with llama.cpp |
| Restore a chat | `cogpu --resume` | Open the local history picker in the current project |
| Forward arguments to the chat tool | `cogpu -- -p 'Hello'` | Pass arguments after the separator unchanged |

The default new allocation tries A100 then L4, prioritizing the last successful type. G4 and H100 have not been tested with a model, so request them with `--gpu`. A T4 runs a smaller model, so cogpu suggests it but never picks it by itself. Waiting ignores this preference. An in-flight request may finish after the deadline. Unknown options can reach the chat tool after allocation. Use `claude --help` for Claude's flags.

## OpenCode and Codex

`cogpu opencode` and `cogpu codex` open those tools instead of Claude Code. Every cogpu option works the same way, for example `cogpu codex --gpu L4 --wait`. Put the tool's own arguments after `--`, such as `cogpu opencode -- run 'Hello'` or `cogpu codex -- resume`. Different tools can share one GPU in separate windows.

cogpu passes the model and connection for that chat only and does not change the tool's own settings. Without `--safe` or YOLO, each tool follows its own permission rules. OpenCode runs commands without asking by default. Use `cogpu opencode --safe` to approve each action. `cogpu codex --safe` starts in a read-only sandbox. Codex's web search needs OpenAI's servers and is off. Codex shows a warning about missing model metadata, which is expected.

## Control page

`cogpu web` opens a page in your browser with a switch for the GPU, your balance and a button that opens a chat in OpenCode. Run it in the folder you want to work in, and keep the terminal open. If [OpenCode](https://opencode.ai) 2 or the Google sign-in is missing, it first offers to set them up in the terminal.

Pick a GPU and turn it on. **A100 or L4** takes whichever is free first. A T4 runs gpt-oss 20B, or your own model if it fits. The page waits for a free GPU up to your saved limit, and you can cancel. When no GPU is free, **Use a T4 instead** ends the wait and requests a T4. **Start chatting** opens a chat in that folder. If you close it, the button returns to the same chat. OpenCode asks before it changes files or runs commands unless YOLO is on.

**Turn off** releases the GPU and ends every chat on it. The page also turns the GPU off after 30 minutes in which the model wrote nothing, unless another window is using it. If you press Ctrl+C or close the terminal, the GPU stays on for 15 minutes, as after any other chat. Closing only the browser tab leaves everything running. Use the address in the terminal to open the page again.

The page and the terminal share one language, which starts as your system's. Change it with the button at the top right, `cogpu settings` or `cogpu config language zh`. cogpu remembers it. The chat is OpenCode's own page and has its own language setting.

Google sometimes answers too late but still turns on a GPU without a name. The page then warns you under **Cost** and offers **Turn it off**. cogpu never does this by itself, because you may have opened that GPU on the Colab website.

The page is only reachable from this computer and needs the key in that address, so do not share it. `--gpu`, `--model`, `--atomic`, `--wait 90`, `--drive`, `--safe` and `--bypass` work as they do in the terminal.

## Other models

Any public GGUF model on Hugging Face can run with llama.cpp. These three each fixed a small program on an L4 with Claude Code, OpenCode and Codex, and are listed in `cogpu settings`. They have not run on an A100. Others are untested.

| Model | Version | Download |
| --- | --- | ---: |
| `unsloth/Qwen3.8-27B-GGUF` | `UD-Q4_K_M` | 17.5 GB |
| `google/gemma-4-26B-A4B-it-qat-q4_0-gguf` | `Q4_0` | 15.6 GB |
| `ggml-org/gpt-oss-20b-GGUF` | `MXFP4` | 12.1 GB |

gpt-oss often opens an answer in a format that llama.cpp rejects. cogpu then asks again, for up to five tries in all.

Check a model first:

```sh
cogpu check unsloth/Qwen3.8-27B-GGUF
cogpu --model unsloth/Qwen3.8-27B-GGUF:Q4_K_M --wait
```

`cogpu check` contacts Hugging Face, not Colab. It picks a common 4-bit version unless you add one after a colon. It refuses models that need a Hugging Face login, support less than 64K of context or are not GGUF, and suggests GGUF versions where it can. The fit is an estimate from the file size. **Tight** means that some layers may run on the CPU, which is slower.

The check pins the exact files, and later chats use the same ones. Run it again to pick up a newer upload. Each chat gets 64K of context. With `--drive`, each version is cached separately. To make a model your default, run `cogpu config model unsloth/Qwen3.8-27B-GGUF`. To return to Qwen4, run `cogpu config model normal`.

### Change the model on the same GPU

Leave every chat on the GPU, then start cogpu with another model within 15 minutes, for example `cogpu --model google/gemma-4-26B-A4B-it-qat-q4_0-gguf`. cogpu keeps the GPU, removes the old model from it and downloads the new one, so you do not wait for a GPU again. Setup is billed as on a new GPU.

cogpu names both models and waits 5 seconds first. Press Ctrl+C in that time to keep the old model and its shutdown timer. After that, a cancelled or failed change releases the GPU. A model that another window is using is never replaced. An unfinished Drive upload is completed first.

## Waiting for a GPU

`cogpu --wait` uses the saved limit, initially 60 minutes. Set a positive whole number of minutes for one run with `cogpu --gpu L4 --wait 90` or `--wait=90`. Put a positional prompt after `--`. To save a limit, run `cogpu config wait 90` or use option **4** in `cogpu settings`. This does not enable waiting by itself. Joining an existing request keeps its original deadline.

Ordinary rounds pause for 60 seconds after trying the selected cards. Each card may involve several API calls. [Colab limits vary](https://research.google.com/colaboratory/faq.html). No fixed hourly allocation allowance is assumed. If the allocation command reports HTTP 429, the current round stops. In wait mode, consecutive throttles pause for 2, 4, 8 and then 10 minutes, or longer if the CLI exposes a larger numeric Retry-After value. A 503 can indicate temporary capacity problems. SSH 429 errors are handled separately.

No new round starts if the next delay would reach the deadline. Ctrl+C cancels waiting, and so does closing the last window. If Colab cannot be reached, cogpu checks again until the deadline and requests nothing until it gets an answer. After allocation the GPU bills during setup. The wait limit does not cap usage time or change the idle shutdown timer.

## Personal defaults

Open `cogpu settings` in your terminal. Choose **1** for the model, **2** for context, **3** for permission prompts or **4** for wait minutes. Use the number or name of a value. Save with **S** or discard with **Q**. **R** restores the original values after you save. Enabling YOLO in the menu requires typing `YOLO` at the confirmation prompt.

| Command | Effect |
| --- | --- |
| `cogpu config` | Show settings locally |
| `cogpu config model atomic` | Prefer AtomicChat. Use `normal` for vLLM or `OWNER/NAME` for another model |
| `cogpu config context 128k` | Prefer 128K on A100 AtomicChat. Use `auto` to follow the runtime |
| `cogpu config bypass on` | Enable YOLO immediately for future chats |
| `cogpu config bypass off` | Stop requesting bypass mode |
| `cogpu config wait 90` | Wait up to 90 minutes when `--wait` is used |
| `cogpu config reset` | Restore normal, auto, bypass off and 60 minutes |

Settings apply to new clients, including resumed chats, across projects for this user. Source and npm installations share `~/.local/share/cogpu/settings.json`. On native Windows, the file is `%USERPROFILE%\.local\share\cogpu\settings.json`. WSL uses the Linux home directory. Until the first save, an existing `default-model` file is honored. These commands never allocate a GPU or change the chat tools' own settings.

**Per-chat overrides** take precedence. Choose `--atomic`, `--normal` or `--model` for the model. Use `--bypass` (alias `--yolo`) to skip most local prompts or `--safe` (alias `--no-bypass`) for manual permissions. The chat tool's own permission flags override saved defaults. Do not combine them with these shortcuts.

> [!WARNING]
> Your computer executes tools even when inference runs on Colab. YOLO can change files and run commands without asking. Use an isolated environment. It cannot remove managed restrictions, change model refusals or fix API errors.

## Model and context

A saved context preference never selects another GPU. Normal and non-A100 sessions stay at 64K. A saved size applies on compatible runtimes. Pass `--context auto` to ignore that preference once.

| Option | Tokens per chat |
| --- | ---: |
| `--context auto` | 256K on a new A100 running AtomicChat, otherwise 64K. Reconnects use the live capacity |
| `--context 64k` | 65,536 |
| `--context 128k` | 131,072 |
| `--context 192k` | 196,608 |
| `--context 256k` | 262,144 |

Explicit command-line sizes above 64K require AtomicChat and select A100. If you have another GPU, requesting an A100 can start a second billable runtime. For example, use `cogpu --atomic --gpu A100 --context 128k --resume` to limit a chat.

A smaller request caps only the new client. To grow a smaller running server, exit all chats on that GPU normally and reconnect with the larger size during the grace period. Avoid `--stop` if you want to reuse the current VM. Growth requires an idle, recognized model process. If loading fails, the launcher attempts to restore the previous size.

## One card or two?

Open another terminal in the same or a different project and repeat the same model and GPU selection. Each chat has separate history. The last chat to leave starts the idle timer. On A100 up to two requests can generate together. Further requests queue.

To keep an A100 and request another GPU, open a second terminal and run `cogpu --gpu L4 --wait`. A second allocation depends on capacity and account limits. Each runtime has its own model, SSH connection and timer. Their memory does not combine.

## Storage

| Option | Behavior on a fresh VM |
| --- | --- |
| Default or `--no-drive` | Download from Hugging Face to temporary storage |
| `--drive` | Authorize Drive, restore a verified cache or download and save in the background |

Drive caches live under `My Drive/cogpu/vllm/<revision>/` or `My Drive/cogpu/atomic/<revision>/`. Other models use `My Drive/cogpu/custom/<revision>/<version>/`. Keeping the first two takes about 82 GB. Restores copy up to two files at once with checksums. Uploads are sequential. Joining an existing runtime does not change its cache policy or trigger an upload.

## Monitor and stop

```sh
cogpu --status
cogpu --monitor --gpu A100 --once
cogpu --stop --gpu A100
```

Omit `--once` for continuous monitoring. Ctrl+C in the monitor only closes the monitor. GPU memory usage and utilization measure different things. Generation speed includes all requests and reasoning. A dash means no sample was available.

| Event | Billing |
| --- | --- |
| GPU allocated, including setup and authorization | Running |
| Last chat exits normally | Running for another 15 minutes |
| Changing the model in that time | Running, with the timer cancelled. A cancelled or failed change releases the GPU |
| Upload still active after 15 minutes | May run for up to 40 minutes total after exit. Colab can end it sooner |
| Computer asleep, offline or powered off, before or during a chat | Ends after at most 30 minutes without contact. Colab can end it sooner, about 19 minutes in one L4 test. Unsaved uploads are lost |
| `cogpu --stop` | Stops the sole managed VM. With several, select a GPU |
| `cogpu --stop --all` | Stops all reserved sessions and interrupts uploads |

Check `colab usage` for the account-wide rate and assignments. A timer can fail. Confirm shutdown with `colab sessions`.

---

[← Installation](../../docs/en/getting-started.md) &nbsp; · &nbsp; [Hardware →](../../docs/en/hardware.md)
