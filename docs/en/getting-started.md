[Home](../../README.md) &nbsp; / &nbsp; 01 &nbsp; Installation &nbsp; · &nbsp; [简体中文](../../docs/zh-CN/getting-started.md)

# Installation and first chat

Every system follows the same three steps. Install cogpu, run `cogpu setup`, then open the [control page](usage.md#control-page) or chat in the terminal. If you have never used Colab, open [colab.research.google.com](https://colab.research.google.com) once and accept its terms first.

`cogpu setup` asks before it installs the Colab CLI, and OpenCode if you have no chat tool yet. It keeps the tools that you have, then signs you in to Google. You can run it again at any time.

## Windows

Windows support is experimental, and Google does not officially support its Colab CLI there. Install Node.js, Python 3.13 and the OpenSSH Client optional feature. If Python is missing, run `winget install Python.Python.3.13` and restart PowerShell. Then install cogpu with `npm.cmd install -g @chentong98/cogpu`. Setup puts the Colab CLI into `%USERPROFILE%\AppData\Local\cogpu\venv`.

Run these checks in PowerShell. They do not allocate a GPU.

```powershell
cogpu.cmd setup
cogpu.cmd doctor
cogpu.cmd login
cogpu.cmd --status
```

To update, repeat the npm install command. To uninstall, first verify your runtimes have stopped, then run `npm.cmd uninstall -g @chentong98/cogpu`. Write `cogpu.cmd` in all examples if PowerShell blocks scripts. Also do so when a command contains `--`, because PowerShell removes it from `cogpu`.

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

## macOS and Linux · Choose one installation method

### Install with npm

You need [Node.js](https://nodejs.org) and Python 3.10 or later.

```sh
npm install -g @chentong98/cogpu
cogpu setup
cogpu doctor
```

`cogpu doctor` checks the tools on your computer. If npm reports `EACCES`, its folder belongs to the system. Run `npm config set prefix ~/.local` and install again. Then make sure that `~/.local/bin` is on your PATH.

To install the development version directly from GitHub instead, use `npm install -g github:zhentong98/cogpu`. Both methods install the launcher and its Python modules. No GPU is requested at install time. If you already installed from source, use `type -a cogpu` to check which copy your shell finds first.

### Install from source

Keep the checkout in place. The launcher in `~/bin` points to it.

```sh
git clone https://github.com/zhentong98/cogpu.git
cd cogpu
./install.sh
export PATH="$HOME/bin:$PATH"
cogpu setup
cogpu status
```

| Location | Purpose |
| --- | --- |
| `~/bin/cogpu` | Symlink to the local launcher |
| `~/.local/share/cogpu/` | Launcher, local session state and monitoring pointers |
| `~/.zshrc`, or `~/.bashrc` if `$SHELL` is bash | PATH check, added once. ZDOTDIR can move `.zshrc` |
| Source checkout | Executable code. Keep it mounted and only install trusted changes |

## Tools that setup installs

You can also install them yourself. cogpu needs OpenSSH, the [Google Colab CLI](https://github.com/googlecolab/google-colab-cli), which needs Python 3.12 or later, and one of [Claude Code](https://code.claude.com/docs/en/setup), [OpenCode](https://opencode.ai/docs) or [Codex](https://developers.openai.com/codex/cli). The control page needs OpenCode 2 or later. `colab ssh --help` must list `--proxy-mode` and `--identity`. Never paste login codes into issues.

On a Linux computer without a keyring, the Colab CLI cannot save your Google sign-in. Setup then offers to keep it in a file that only your user can read. The file is not encrypted.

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
