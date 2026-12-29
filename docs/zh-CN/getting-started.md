[首页](../../README.zh-CN.md) &nbsp; / &nbsp; 01 &nbsp; 安装与卸载 &nbsp; · &nbsp; [English](../../docs/en/getting-started.md)

# 从安装到第一次回答

## Windows

安装 Node.js、Python 3.13 和 Windows OpenSSH 客户端。在 PowerShell 运行 `npm.cmd install -g @chentong98/cogpu`，再用 `cogpu.cmd --version` 确认版本至少为 `0.1.0`。缺少 Python 时运行 `winget install Python.Python.3.13`，然后重新打开 PowerShell。Windows 原生模式下，`cogpu setup` 经确认后在用户目录 `%USERPROFILE%\AppData\Local\cogpu\venv` 安装 Colab CLI，或通过 WinGet 安装 Claude Code。已有工具会保留。安装后运行 `cogpu doctor`，首次使用运行 `cogpu login` 完成 Google 授权。即使没有 Claude Code，仍可用 `cogpu --stop` 关停现有会话。

在 PowerShell 中运行以下命令检查依赖和登录状态，不会申请显卡。

```powershell
cogpu.cmd setup
cogpu.cmd doctor
cogpu.cmd login
cogpu.cmd --status
```

更新时重新执行 npm 安装命令。卸载前确认显卡已关闭，再运行 `npm.cmd uninstall -g @chentong98/cogpu`。如果 PowerShell 限制脚本执行，文中的 `cogpu` 都可以写成 `cogpu.cmd`。

### 可选的 WSL 2 模式

如需使用 Ubuntu，在 PowerShell 设置 `$env:COGPU_WINDOWS_BACKEND = 'wsl'`。在 Ubuntu 24.04 或更新版本的终端补齐以下依赖。Colab CLI 需要 Python 3.12，更早的版本没有自带。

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

确认支持 `--proxy-mode` 和 `--identity`，按提示登录。回到 PowerShell，运行以下命令检查配置和连接，不会申请 GPU。

```powershell
cogpu.cmd config
cogpu.cmd --status
```

设置和会话保存在该 Linux 用户目录中。监控和关停 GPU 时请使用同一个发行版。如果 WSL 无法访问，请直接到 Colab 核对并关停运行时。首次聊天请在空目录中运行。Windows 用户可跳过下方 macOS 安装步骤。

## macOS 和 Linux · 确认本机环境

在 Mac 终端执行。下面的命令只检查环境和账号，不分配新显卡。

```sh
command -v bash python3 ssh ssh-keygen colab claude
colab version
colab ssh --help
claude --version
colab usage
```

每个命令应该都有对应路径。Colab CLI 需要 Python 3.12 以上版本，cogpu 自身只需 3.10。确认 SSH 子命令列出了 `--proxy-mode` 和 `--identity`。无需预先创建个人 SSH 密钥。缺什么就先按 [Google Colab CLI](https://github.com/googlecolab/google-colab-cli) 和聊天工具的说明安装。聊天工具可选 [Claude Code](https://code.claude.com/docs/en/setup)、[OpenCode](https://opencode.ai/docs) 或 [Codex](https://developers.openai.com/codex/cli)，装一个就行。实测组合为 Colab CLI 0.8.1、Claude Code 2.1.322。新版 CLI 若改了输出格式，先核对 `colab status -s cogpu`。

Colab CLI 0.8.1 通过 `colab usage` 触发登录，凭据由系统钥匙串管理。看到授权提示时按 CLI 指引操作。确认账号、余额和当前用量。不要把验证码、授权链接或密钥发给他人。

## macOS 和 Linux · 选择一种安装方式

### 用 npm 安装

安装 Node.js 和 npm 后，运行以下命令。安装后的命令名仍是 `cogpu`。

```sh
npm install -g @chentong98/cogpu
cogpu --version
cogpu --help
```

也可改用 `npm install -g github:zhentong98/cogpu` 安装 GitHub 上的开发版。两种方式都会安装启动器和配套的 Python 模块。仍需自行安装 Colab CLI、聊天工具和 Python 3.12 以上版本。安装过程不申请显卡。已经用源码安装的用户可用 `type -a cogpu` 检查终端优先使用哪个版本。

### 从源码安装

如果还没有代码，先克隆仓库。已有本地副本时跳过克隆，直接进入现有目录。

```sh
git clone https://github.com/zhentong98/cogpu.git
cd cogpu
```


如果仓库放在外接盘，进入目录时给完整路径加引号。例如 `cd "/Volumes/External Disk/Projects/cogpu"`。在仓库根目录安装。

```sh
./install.sh
export PATH="$HOME/bin:$PATH"
command -v cogpu
cogpu --help
cogpu --status
```

安装器可以重复运行。相同的 PATH 设置只追加一次。若 `~/bin/cogpu` 已被其他程序占用，它会停止，先运行 `ls -l "$HOME/bin/cogpu"` 查看目标。不要覆盖其他程序。

| 位置 | 用途 |
| --- | --- |
| `~/bin/cogpu` | 指向本机启动器的软链接 |
| `~/.local/share/cogpu/launch` | 记录仓库脚本位置；外接盘不在时仍能提示 |
| `~/.local/share/cogpu/last-gpu` | 上次成功使用的显卡型号 |
| `~/.local/share/cogpu/save-status` | 最近一次云盘状态摘要，可能滞后 |
| `${ZDOTDIR:-$HOME}/.zshrc`，`$SHELL` 为 bash 时是 `~/.bashrc` | 带 `# cogpu` 标记的 PATH 检查，不写模型地址或令牌 |

## 在空目录测试

这一步开始会申请显卡。先新建并进入一个空目录。以下命令在 PowerShell、macOS 和 Linux 终端都能使用，不要求 Google Drive 授权。Claude Code 仍可能附带全局设置、工具定义和插件上下文。

```sh
cogpu --wait
```

**什么时候可以输入？** 看到「已拿到显卡」只是分配成功。还要下载、校验、加载和编译。等 Claude Code 界面出现，输入「你好」，确认收到完整中文回复。若界面要求确认目录信任，先确认路径确实是刚创建的测试目录。

**结束后怎么验证？** 在 Claude Code 输入 `/exit`，等返回终端。若不打算复用，立即运行：

```sh
cogpu --stop
cogpu --status
colab sessions
```

只想测一句也可以直接执行下面这条命令。它仍可能产生 GPU 费用，完成后也有保留期。

```sh
cogpu --wait -p '你好' --no-session-persistence
```

## 用于自己的项目

先确认项目允许把代码和上下文交给外部服务。在已获准使用的项目目录里运行 `cogpu`。默认不访问云盘，想启用缓存可用 `cogpu --drive`。这只影响模型缓存，不阻止对话发往 Colab。普通订阅会话继续用 `claude`。

## 更新、移动或卸载

**npm 安装**可重复运行安装命令更新。卸载前请先关闭自己的运行时，再执行 `npm uninstall -g @chentong98/cogpu`。本机偏好和源码目录都会保留。

**源码安装**按下面的步骤处理。

- 更新代码前先检查 `git status`。启动器直接运行仓库里的脚本，路径没变就无需重装。已启动的进程不会自动切换版本。
- 更换硬盘或目录后，在新位置执行 `./install.sh`。即使目录含空格，也要给完整路径加上引号。
- 卸载前先运行 `cogpu --stop` 并检查 `colab sessions`。核对软链接指向上表的启动器后，删除该软链接和本工具的本机目录。若其他工具也依赖 `~/bin`，保留 PATH 设置。否则可从上表的 shell 启动文件删除带 `# cogpu` 的那一行。
- 卸载本机启动器不会删除 Google Drive 的模型副本，也不会注销 Google 或 Claude 账号。

---

[命令与费用 →](../../docs/zh-CN/usage.md)
