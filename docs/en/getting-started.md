[Home](../../README.md) &nbsp; / &nbsp; 01 &nbsp; Installation &nbsp; · &nbsp; [简体中文](../../docs/zh-CN/getting-started.md)

# Installation and first chat

## Windows

Install Node.js, Python 3.13 and the OpenSSH Client optional feature. In PowerShell, run `npm.cmd install -g @chentong98/cogpu` and check `cogpu.cmd --version` (at least `0.2.0`). If Python is missing, run `winget install Python.Python.3.13` and restart PowerShell. Native `cogpu setup` asks before installing Colab CLI into `%USERPROFILE%\AppData\Local\cogpu\venv` or installing Claude Code via WinGet. Existing tools are reused. Run `cogpu doctor` and then `cogpu login` to authorize Google. You can still stop a session without Claude Code.

Run these checks in PowerShell. They do not allocate a GPU.

```powershell
cogpu.cmd setup
cogpu.cmd doctor
cogpu.cmd login
cogpu.cmd --status
```

To update, repeat the npm install command. To uninstall, first verify your runtimes have stopped, then run `npm.cmd uninstall -g @chentong98/cogpu`. If PowerShell blocks scripts, use `cogpu.cmd` for all examples.

### Optional WSL 2 mode

Set `$env:COGPU_WINDOWS_BACKEND = 'wsl'` in PowerShell. Install the missing tools below in Ubuntu 24.04 or later. The Colab CLI needs Python 3.12, which older releases do not include.

```bash
sudo apt update
sudo apt install -y git curl openssh-client python3 pipx procps
export PATH="$HOME/.local/bin:$PATH"
pipx install google-colab-cli
curl -fsSL https://claude.ai/install.sh | bash
claude --version
colab ssh --help
colab usage
```

Check for `--proxy-mode` and `--identity`. Sign in when prompted. Back in PowerShell, check the connection without allocating a GPU.

```powershell
cogpu.cmd config
cogpu.cmd --status
```

Settings and sessions live in the selected Linux user account. Keep using the same distribution to monitor and stop GPUs. If WSL is inaccessible, check active sessions in Colab directly. Run chats from an empty folder. Skip the macOS installation steps below.

## macOS and Linux · Check dependencies

Install Git, OpenSSH, Python 3.12 or later, the [Google Colab CLI](https://github.com/googlecolab/google-colab-cli) and one of [Claude Code](https://code.claude.com/docs/en/setup), [OpenCode](https://opencode.ai/docs) or [Codex](https://developers.openai.com/codex/cli). The Colab CLI sets the Python version. cogpu itself needs only 3.10. The source installer sets up PATH for zsh and Bash. Run these checks before spending compute units.

```sh
command -v git bash ssh ssh-keygen python3 colab claude
python3 --version
colab version
colab ssh --help
claude --version
colab usage
```

If you use OpenCode or Codex, check `opencode` or `codex` instead of `claude`. Look for `--proxy-mode` and `--identity`. Sign in through Google's own prompt. Never paste login codes into issues. Review the [Colab FAQ](https://research.google.com/colaboratory/faq.html) for remote-access restrictions and plan eligibility.

## macOS and Linux · Choose one installation method

### Install with npm

Install the public npm package with Node.js and npm. The command is `cogpu`.

```sh
npm install -g @chentong98/cogpu
cogpu --version
cogpu --help
```

To install the development version directly from GitHub instead, use `npm install -g github:zhentong98/cogpu`. Both methods install the launcher and its Python modules. You still need the Colab CLI, a chat tool and Python 3.12+. No GPU is requested at install time. If you already installed from source, use `type -a cogpu` to check which copy your shell finds first.

### Install from source

Keep the checkout in place. The launcher in `~/bin` points to it.

```sh
git clone https://github.com/zhentong98/cogpu.git
cd cogpu
./install.sh
export PATH="$HOME/bin:$PATH"
cogpu --help
cogpu --status
```

| Location | Purpose |
| --- | --- |
| `~/bin/cogpu` | Symlink to the local launcher |
| `~/.local/share/cogpu/` | Launcher, local session state and monitoring pointers |
| `~/.zshrc`, or `~/.bashrc` if `$SHELL` is bash | PATH check, added once. ZDOTDIR can move `.zshrc` |
| Source checkout | Executable code. Keep it mounted and only install trusted changes |

## First chat

> [!WARNING]
> Open an empty folder in PowerShell or Terminal. This step can incur charges. A new runtime downloads about 45.5 GB for the default build. Even a short greeting can include project instructions and tool definitions.

```sh
cogpu --gpu A100 --wait
```

Ask for a greeting. Enter `/exit` in Claude Code. Wait for disconnection, then run these in the shell to stop the GPU immediately.

```sh
cogpu --stop --gpu A100
cogpu --status
colab sessions
```

## Update or uninstall

**npm** · Repeat the npm install command to update. To remove the package, run `npm uninstall -g @chentong98/cogpu`. This leaves local preferences and any source checkout intact. Stop your active runtimes before removing the command.

**Source install** · Run `git status` before updating. For a clean main checkout, use `git pull --ff-only`. Rerun the installer if the checkout moves. Existing processes keep their prior configuration.

Before uninstalling, stop the runtimes you own and verify the account. Inspect `readlink ~/bin/cogpu` before removing the symlink and its launcher directory. Keep the PATH entry if other scripts use it. Removing the launcher leaves Google Drive files and account logins intact.

---

[Commands →](../../docs/en/usage.md)
