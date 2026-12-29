[Home](README.md) &nbsp; / &nbsp; 07 &nbsp; Security &nbsp; · &nbsp; [简体中文](docs/zh-CN/security.md)

# Security

Use [private vulnerability reporting](https://github.com/zhentong98/cogpu/security/advisories/new) for security issues. Never post raw logs, SSH keys, authorization links, session headers or conversation data. Only use trusted runtimes. Model inputs leave your computer and Drive authorization may grant the VM access to unrelated files. Check all sessions before shutting down. The launcher manages the reserved names listed in the [README](README.md).

## Local permissions

The launcher leaves each chat tool's permissions unchanged on a fresh install. OpenCode runs commands without asking by default. Use `cogpu opencode --safe` to approve each one. In the control page it asks first. Enabling YOLO can allow local command execution and file writes without most prompts across future projects. Use `cogpu --safe` for one manual session or `cogpu config bypass off` to disable the saved preference. Keep your settings file private.

## Trust boundaries

| Boundary | What to review |
| --- | --- |
| Local checkout | Updates run directly from your checkout. Review diffs and installer changes |
| SSH | A temporary identity and session header protect the loopback gateway. The first connection trusts the runtime host key |
| Remote VM | The chat tool can include system prompts, tools, project instructions and file contents even in a short request |
| Control page | `cogpu web` listens only on this computer. Anyone who can use this computer and has the address from your terminal can start billing and open OpenCode in your folder. Do not share the address |
| Hugging Face | `cogpu check` and `--model OWNER/NAME` look the model up from your computer without an account. Hugging Face sees the model name and your IP address |
| Google Drive | Optional mounting may grant the runtime access to unrelated files. Check the account and requested permissions |
| Logs | CLI history, terminal scrollback, chat sessions and VM output may outlive the launcher |

## Incident response

Stop the affected runtime and check `colab sessions`. Revoke exposed credentials with their issuer. Removing a screenshot or commit does not revoke a key. Include only redacted reproduction steps and relevant version information in a private report.

---

[← Architecture](docs/en/architecture.md) &nbsp; · &nbsp; [Contributing →](CONTRIBUTING.md)
