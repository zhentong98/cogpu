[Home](../../README.md) &nbsp; / &nbsp; 01 &nbsp; Installation &nbsp; · &nbsp; [简体中文](../../docs/zh-CN/getting-started.md)

# Installation and first chat

## Windows

Follow the [PowerShell instructions](../../README.md). If Python is missing, run `winget install Python.Python.3.13` and restart PowerShell. Native `cogpu setup` asks before installing Colab CLI into `%USERPROFILE%\AppData\Local\cogpu\venv` or installing Claude Code via WinGet. Existing tools are reused. Run `cogpu doctor` and then `cogpu login` to authorize Google. You can still stop a session without Claude Code.

### Optional WSL 2 mode

Set `$env:COGPU_WINDOWS_BACKEND = 'wsl'` in PowerShell. Install the missing tools below in Ubuntu.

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

## 1 · Check your Mac

Install Git, curl, OpenSSH, Python 3.10 or later, [Claude Code](https://code.claude.com/docs/en/setup) and the [Google Colab CLI](https://github.com/googlecolab/google-colab-cli). Use zsh for the automatic PATH setup. Run these checks before spending compute units.

```sh
command -v git bash curl ssh ssh-keygen python3 colab claude
python3 --version
colab version
colab ssh --help
claude --version
colab usage
```

Look for `--proxy-mode` and `--identity`. Sign in through Google's own prompt. Never paste login codes into issues. Review the [Colab FAQ](https://research.google.com/colaboratory/faq.html) for remote-access restrictions and plan eligibility.

## 2 · Choose one installation method

### Install with npm

Install the public npm package with Node.js and npm. The command is `cogpu`.

```sh
npm install -g @chentong98/cogpu
cogpu --version
cogpu --help
```

To install the development version directly from GitHub instead, use `npm install -g github:zhentong98/cogpu`. Both methods install the launcher and its Python modules. You still need the Colab CLI, Claude Code and Python 3.10+. No GPU is requested at install time. If you already installed from source, use `type -a cogpu` to check which copy your shell finds first.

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
| `~/.zshrc` | PATH check, added once unless ZDOTDIR selects another file |
| Source checkout | Executable code. Keep it mounted and only install trusted changes |

## 3 · Try a short conversation

> [!WARNING]
> This step can incur charges. A new runtime downloads about 45.5 GB for the default build. Even a short greeting can include project instructions and tool definitions.

```sh
cd "$(mktemp -d)" && cogpu --gpu A100 --wait
```

Ask for a greeting. Enter `/exit` in Claude Code. Wait for disconnection, then run these in the shell to stop the GPU immediately.

```sh
cogpu --stop --gpu A100
cogpu --status
colab sessions
```

## Update or uninstall

**npm** · Repeat the npm install command to update. To remove the package, run `npm uninstall -g @chentong98/cogpu`. This leaves local preferences and any source checkout intact. Stop your active runtimes before removing the command.

**Source** · Run `git status` before updating. For a clean main checkout, use `git pull --ff-only`. Rerun the installer if the checkout moves. Existing processes keep their prior configuration.

Before uninstalling, stop the runtimes you own and verify the account. Inspect `readlink ~/bin/cogpu` before removing the symlink and its launcher directory. Keep the PATH entry if other scripts use it. Removing the launcher leaves Google Drive files and account logins intact.

---

[Commands →](../../docs/en/usage.md)
