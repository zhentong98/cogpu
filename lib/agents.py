"""Coding agents that can chat with the model.

Each launcher returns the arguments and environment for one chat. Settings last for
that chat only, so the user's own configuration files stay untouched. The session key
goes in the environment because other users can read command lines.
"""
from collections import namedtuple
import json
import os
import shutil

WINDOWS = os.name == "nt"

# permissions maps on (YOLO) and off (--safe) to arguments. native lists the agent's own
# permission flags, which must not be combined with ours.
Agent = namedtuple("Agent", "title install permissions native launch")


def find(name):
    if not WINDOWS:
        return shutil.which(name)
    # npm installs OpenCode and Codex as .cmd files.
    return shutil.which(name + ".exe") or (shutil.which(name + ".cmd") if name in AGENTS else None)


def resume(name, args):
    """Translate --resume [ID], which only Claude Code knows."""
    if name == "claude" or "--resume" not in args:
        return args
    at = args.index("--resume")
    chosen = args[at+1:at+2] if args[at+1:at+2] and not args[at+1].startswith("-") else []
    rest = [*args[:at], *args[at+1+len(chosen):]]
    if name == "codex":
        return ["resume", *chosen, *rest]
    return [*(["--session", *chosen] if chosen else ["--continue"]), *rest]


def command(name, url, key, model, limit, mode, args):
    agent, args = AGENTS[name], resume(name, list(args))
    return agent.launch(url, key, model, limit, mode, agent.permissions.get(mode, []), args)


def claude(url, key, model, limit, mode, flags, args):
    return ["--model", model, *flags, *args], {
        "ANTHROPIC_BASE_URL": url, "ANTHROPIC_AUTH_TOKEN": "vllm", "ANTHROPIC_API_KEY": "",
        "ANTHROPIC_CUSTOM_HEADERS": f"X-CC-Session: {key}",
        "CLAUDE_CODE_MAX_CONTEXT_TOKENS": str(limit), "CLAUDE_CODE_MAX_OUTPUT_TOKENS": "8192"}


def opencode(url, key, model, limit, mode, flags, args):
    config = {
        "model": f"cogpu/{model}", "small_model": f"cogpu/{model}",
        "provider": {"cogpu": {
            "npm": "@ai-sdk/anthropic", "name": "cogpu",
            "options": {"baseURL": url+"/v1", "apiKey": "cogpu", "headers": {"X-CC-Session": key}},
            "models": {model: {"name": model, "limit": {"context": limit, "output": 8192}}}}}}
    if mode == "off":
        config["permission"] = {"*": "ask"}
    # The shared background service would ignore this environment. Flags follow the subcommand.
    if args and args[0] == "serve":  # Always a private server. It asks or not as the configuration says.
        return list(args), {"OPENCODE_CONFIG_CONTENT": json.dumps(config)}
    split = 1 if args and not args[0].startswith("-") else 0
    return [*args[:split], "--standalone", *flags, *args[split:]], {"OPENCODE_CONFIG_CONTENT": json.dumps(config)}


def codex(url, key, model, limit, mode, flags, args):
    settings = {
        "model_provider": "cogpu", "model_providers.cogpu.name": "cogpu",
        "model_providers.cogpu.base_url": url+"/v1", "model_providers.cogpu.wire_api": "responses",
        "model_providers.cogpu.env_http_headers.X-CC-Session": "COGPU_SESSION",
        "model_context_window": limit, "model_auto_compact_token_limit": limit*3//4,
        "web_search": "disabled"}  # OpenAI runs this tool. Our server cannot.
    config = [part for name, value in settings.items() for part in ("-c", f"{name}={value}")]
    return [*config, "--model", model, *flags, *args], {"COGPU_SESSION": key}


AGENTS = {
    "claude": Agent("Claude Code", "https://code.claude.com/docs/en/setup",
                     {"on": ["--dangerously-skip-permissions"], "off": ["--permission-mode", "manual"]},
                     ("--permission-mode", "--dangerously-skip-permissions", "--allow-dangerously-skip-permissions"),
                     claude),
    "opencode": Agent("OpenCode", "https://opencode.ai/docs", {"on": ["--auto"], "off": []}, ("--auto",), opencode),
    "codex": Agent("Codex", "https://developers.openai.com/codex/cli",
                    {"on": ["--dangerously-bypass-approvals-and-sandbox"],
                     "off": ["--ask-for-approval", "on-request", "--sandbox", "read-only"]},
                    ("--ask-for-approval", "-a", "--sandbox", "-s", "--approve-for-me",
                     "--dangerously-bypass-approvals-and-sandbox"), codex),
}
