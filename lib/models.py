"""The built-in models and any GGUF model on Hugging Face. A check never requests a GPU."""
import json
from pathlib import Path
import re
import ssl
import tempfile
import urllib.error
import urllib.parse
import urllib.request

NORMAL = "qwen4:35b-a3b"
ATOMIC = "qwen4-atomic"
# Each fixed a small program on a Colab L4 with Claude Code, OpenCode and Codex.
TRIED = ("unsloth/Qwen3.8-27B-GGUF:UD-Q4_K_M", "google/gemma-4-26B-A4B-it-qat-q4_0-gguf:Q4_0",
         "ggml-org/gpt-oss-20b-GGUF:MXFP4")
SMALL = TRIED[2]  # The one for a T4, which cannot hold Qwen4.
FOLDER = Path.home()/".local/share/cogpu/models"
NAME = re.compile(r"[\w.-]+/[\w.-]+(:[\w.-]+)?", re.ASCII)
QUANT = re.compile(r"(?:UD-)?(?:I?Q\d(?:_[A-Z0-9]+)*|MXFP4|BF16|F16|F32)(?![A-Z0-9])", re.IGNORECASE)
SHARD = re.compile(r"-(\d{5})-of-\d{5}$")
EXTRAS = ("mmproj", "imatrix", "mtp-", "eagle", "draft", "lora")
PREFERRED = ("q4_k_m", "ud-q4_k_m", "q4_k_s", "ud-q4_k_s", "q4_0", "mxfp4")
PUBLISHERS = ("unsloth", "ggml-org", "lmstudio-community", "bartowski")
MEMORY = {"A100": 42.9e9, "L4": 24.1e9, "G4": 102e9, "H100": 85e9, "T4": 15.6e9}
ROOM = 6e9  # A rough allowance for 64K of context and buffers.
CONTEXT = 65536


def custom(model):
    return model not in (NORMAL, ATOMIC)


def flag(model):
    return {NORMAL: "--normal", ATOMIC: "--atomic"}.get(model, "--model "+model)


def title(model):
    return {NORMAL: "原版 Qwen4 · vLLM", ATOMIC: "AtomicChat · llama.cpp"}.get(model, model+" · llama.cpp"+untested(model))


def untested(model):
    return "" if model in TRIED else " · 未测试"


def fit(size, card):
    if size > MEMORY[card]:
        return "no"
    return "yes" if size+ROOM <= MEMORY[card] else "tight"


def ask(path, **query):
    url = "https://huggingface.co/api/models"+path+"?"+urllib.parse.urlencode(query, doseq=True)
    context = ssl.create_default_context()
    if not context.get_ca_certs() and Path("/etc/ssl/cert.pem").exists():
        context.load_verify_locations("/etc/ssl/cert.pem")  # Python from python.org on a Mac has none.
    try:
        with urllib.request.urlopen(url, timeout=20, context=context) as response:
            return json.load(response)
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403, 404):
            raise RuntimeError("在 Hugging Face 找不到这个公开模型，请核对名称。") from None
        raise RuntimeError(f"Hugging Face 暂时无法查询（{exc.code}），请稍后再试。") from None
    except (OSError, ValueError):
        raise RuntimeError("连不上 Hugging Face，请检查网络。") from None


def variants(files):
    """Group the shards of each model file under its quantization, such as Q4_K_M."""
    groups = {}
    for name in sorted(files):
        base = name.rsplit("/", 1)[-1]
        if base.endswith(".gguf") and not any(word in base.lower() for word in EXTRAS):
            groups.setdefault(SHARD.sub("", name[:-5]), []).append(name)
    result = {}
    for path in sorted(groups, key=lambda path: path.count("/")):  # Prefer files outside subfolders.
        stem = path.rsplit("/", 1)[-1]
        found = QUANT.findall(stem)
        label = found[-1].upper() if found else stem
        result.setdefault(stem if label in result else label, groups[path])
    return result


def choose(repo, wanted, options):
    names = {label.lower(): label for label in options}
    for key in (wanted.lower(), "ud-"+wanted.lower()) if wanted else PREFERRED:
        if key in names:
            return names[key]
    if not wanted and len(options) == 1:
        return next(iter(options))
    shown, form = "、".join(options), f"{repo}:{next(iter(options))}"
    raise RuntimeError(f"没有 {wanted} 这个版本，可选：{shown}。写法：{form}" if wanted else f"请选一个版本，可选：{shown}。写法：{form}")


def check(name):
    """Look a model up, pin its current files and remember them. Return what the machine needs."""
    name = re.sub(r"^https?://huggingface\.co/([^/]+/[^/?#]+).*$", r"\1", name)
    if not NAME.fullmatch(name) or ".." in name:
        raise ValueError("模型名称要写成 作者/模型 或 作者/模型:版本，例如 unsloth/Qwen3.8-27B-GGUF:Q4_K_M。")
    repo, _, wanted = name.partition(":")
    info = ask("/"+repo, blobs="true")
    repo = info["id"]
    if info.get("gated"):
        raise RuntimeError(f"{repo} 要先登录并同意条款才能下载，cogpu 不会使用你的 Hugging Face 账号。请换一个公开版本。")
    files = {item["rfilename"]: [item.get("size"), (item.get("lfs") or {}).get("sha256")] for item in info["siblings"]}
    options = variants(files)
    if not options:
        found = ask("", filter=["base_model:quantized:"+repo, "gguf"], sort="downloads", limit=50)
        trusted = [item["id"] for item in found if item["id"].split("/")[0] in (*PUBLISHERS, repo.split("/")[0])]
        raise RuntimeError(f"{repo} 不是 GGUF 格式，暂时不能用。" + (
            f"可以改用：{'、'.join(trusted[:4])}" if trusted else "请在 Hugging Face 找它的 GGUF 版本。"))
    label = choose(repo, wanted, options)
    names = options[label]
    shard = SHARD.search(names[0][:-5])
    if shard and (shard[1] != "00001" or len(names) != int(names[0][-10:-5])):
        raise RuntimeError(f"{repo}:{label} 的文件不齐，请换一个版本。")
    projectors = sorted((item for item in files if item.endswith(".gguf") and "mmproj" in item.lower()),
                        key=lambda item: ("-F16" not in item.upper(), item))
    chosen = {item: files[item] for item in [*names, *projectors[:1]]}
    for item, (size, digest) in chosen.items():
        if not re.fullmatch(r"[\w./+-]+", item, re.ASCII) or ".." in item or item.startswith("/"):
            raise RuntimeError(f"{repo} 的文件名含有不支持的字符。")
        if not size or not re.fullmatch("[0-9a-f]{64}", digest or ""):
            raise RuntimeError(f"{repo} 没有提供文件校验值，无法确认下载是否完整。")
    context = (info.get("gguf") or {}).get("context_length") or 0
    if context < CONTEXT:
        raise RuntimeError(f"{repo} 最多只支持 {context//1024}K 上下文，写代码至少需要 64K。" if context else
                           f"查不到 {repo} 的上下文长度，无法确认能不能用。")
    spec = dict(model=f"{repo}:{label}", repo=repo, revision=info["sha"], files=chosen, weights=names[0],
                projector=projectors[0] if projectors else None, size=sum(size for size, _ in chosen.values()))
    for key in {name, spec["model"]}:
        remember(key, spec)
    return spec


def saved(name):
    return FOLDER/(re.sub("[/:]", "--", name.lower())+".json")


def remember(name, spec):
    FOLDER.mkdir(mode=0o700, parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile("w", dir=FOLDER, encoding="utf8", delete=False) as file:
        json.dump(spec, file)
    Path(file.name).replace(saved(name))


def load(name):
    """Use the files pinned by the last check, so a running GPU stays reachable without Hugging Face."""
    try:
        spec = json.loads(saved(name).read_text(encoding="utf8"))
        return {key: spec[key] for key in ("model", "repo", "revision", "files", "weights", "projector", "size")}
    except (OSError, ValueError, KeyError, TypeError):
        return check(name)


def report(spec):
    words = {"yes": "装得下", "tight": "偏紧，可能较慢", "no": "装不下"}
    fits = {card: fit(spec["size"], card) for card in ("A100", "L4", "T4")}
    if spec["model"] == SMALL:
        fits["T4"] = "yes"  # Measured: every layer stays on the GPU.
    lines = [f"模型  {spec['model']}",
             f"下载  {spec['size']/1e9:.1f} GB，{'可以看图' if spec['projector'] else '只支持文字'}",
             *(f"{card:<5} {words[answer]}（估算）" for card, answer in fits.items()),
             "状态  已在 Colab 显卡上试过聊天和改文件。" if spec["model"] in TRIED else
             "状态  未测试。这里只核对格式和大小，不保证能正常聊天或改文件。"]
    if fits["A100"] != "no":
        lines.append(f"使用  cogpu --model {spec['model']}（会申请显卡并计费）")
    return "\n".join(lines)
