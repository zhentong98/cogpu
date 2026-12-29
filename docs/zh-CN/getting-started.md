[首页](../../README.zh-CN.md) &nbsp; / &nbsp; 01 &nbsp; 安装与卸载 &nbsp; · &nbsp; [English](../../docs/en/getting-started.md)

# 从安装到第一次回答

所有系统都是同样三步：安装 cogpu，运行 `cogpu setup`，再打开[控制网页](usage.md#网页控制)或在终端聊天。从没用过 Colab 的账号，请先打开一次 [colab.research.google.com](https://colab.research.google.com) 并接受条款。

`cogpu setup` 会先问你，再安装 Colab 命令行工具。还没有聊天工具时，也会问要不要安装 OpenCode。已有的工具会保留。最后登录 Google。可以随时重新运行。

## Windows

Windows 是实验版，Google 官方也没有支持在 Windows 上使用它的 Colab 命令行工具。先安装 Node.js、Python 3.13 和 Windows OpenSSH 客户端。缺少 Python 时运行 `winget install Python.Python.3.13`，然后重新打开 PowerShell。再用 `npm.cmd install -g @chentong98/cogpu` 安装 cogpu。setup 会把 Colab 命令行工具装到 `%USERPROFILE%\AppData\Local\cogpu\venv`。

在 PowerShell 中运行以下命令检查依赖和登录状态，不会申请显卡。

```powershell
cogpu.cmd setup
cogpu.cmd doctor
cogpu.cmd login
cogpu.cmd --status
```

更新时重新执行 npm 安装命令。卸载前确认显卡已关闭，再运行 `npm.cmd uninstall -g @chentong98/cogpu`。PowerShell 限制脚本执行时，请把文中的 `cogpu` 写成 `cogpu.cmd`。命令里有 `--` 时也要这样写，因为 PowerShell 会把 `cogpu` 后面的 `--` 去掉。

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

## macOS 和 Linux · 选择一种安装方式

### 用 npm 安装

需要 [Node.js](https://nodejs.org) 和 Python 3.9 以上版本。

```sh
npm install -g @chentong98/cogpu
cogpu setup
cogpu doctor
```

`cogpu doctor` 检查本机工具。如果 npm 提示 `EACCES`，说明它的文件夹属于系统。运行 `npm config set prefix ~/.local` 后重新安装，并确认 `~/.local/bin` 在 PATH 里。

也可改用 `npm install -g github:zhentong98/cogpu` 安装 GitHub 上的开发版。两种方式都会安装启动器和配套的 Python 模块。安装过程不申请显卡。已经用源码安装的用户可用 `type -a cogpu` 检查终端优先使用哪个版本。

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
cogpu setup
cogpu status
```

安装器可以重复运行。相同的 PATH 设置只追加一次。若 `~/bin/cogpu` 已被其他程序占用，它会停止，先运行 `ls -l "$HOME/bin/cogpu"` 查看目标。不要覆盖其他程序。

| 位置 | 用途 |
| --- | --- |
| `~/bin/cogpu` | 指向本机启动器的软链接 |
| `~/.local/share/cogpu/launch` | 记录仓库脚本位置；外接盘不在时仍能提示 |
| `~/.local/share/cogpu/last-gpu` | 上次成功使用的显卡型号 |
| `~/.local/share/cogpu/save-status` | 最近一次云盘状态摘要，可能滞后 |
| `${ZDOTDIR:-$HOME}/.zshrc`，`$SHELL` 为 bash 时是 `~/.bashrc` | 带 `# cogpu` 标记的 PATH 检查，不写模型地址或令牌 |

## setup 会安装的工具

也可以自己装。cogpu 需要 OpenSSH、[Google Colab CLI](https://github.com/googlecolab/google-colab-cli)（需要 Python 3.12 以上版本），以及 [Claude Code](https://code.claude.com/docs/en/setup)、[OpenCode](https://opencode.ai/docs)、[Codex](https://developers.openai.com/codex/cli) 其中一个。控制网页需要 OpenCode 2 以上版本。`colab ssh --help` 里要有 `--proxy-mode` 和 `--identity`。不要把验证码、授权链接或密钥发给他人。

Linux 电脑没有系统钥匙串时，Colab 命令行工具无法保存 Google 登录。setup 会问你是否改存到只有你能读取的文件里，这个文件没有加密。

## 在空目录测试

这一步开始会申请显卡。先新建并进入一个空目录。以下命令在 PowerShell、macOS 和 Linux 终端都能使用，不要求 Google Drive 授权。Claude Code 仍可能附带全局设置、工具定义和插件上下文。

```sh
cogpu --wait
```

**什么时候可以输入？** 看到「已拿到 A100，开始准备模型」（也可能是 L4）只是分配成功。还要下载、校验、加载和编译。等 Claude Code 界面出现，输入「你好」，确认收到完整中文回复。若界面要求确认目录信任，先确认路径确实是刚创建的测试目录。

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
