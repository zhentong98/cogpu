[首页](../../README.zh-CN.md) &nbsp; / &nbsp; 08 &nbsp; 贡献指南 &nbsp; · &nbsp; [English](../../CONTRIBUTING.md)

# 维护指南

## 目录

| 文件 | 修改什么 |
| --- | --- |
| `lib/cli.py` | 三个系统共用的命令和参数。`bin/cogpu` 只负责启动它 |
| `lib/owner.py`、`lib/remote/launch.py` | 显卡分配、关机和远端模型加载流程 |
| `lib/progress.py` | 进度显示和云盘保存提示 |
| `lib/agents.py` | Claude Code、OpenCode 和 Codex 的启动参数 |
| `lib/models.py` | 内置模型，以及 Hugging Face 模型的检查 |
| `lib/web.py`、`lib/web.html` | 控制页的服务和页面 |
| `lib/preferences.py`、`lib/doctor.py` | 个人设置和本机依赖检查 |
| `lib/runtimes.py`、`lib/drive.py` | 显卡会话的查找与选择、云盘授权 |
| `lib/chats.py` | 多个聊天窗口的登记、共享连接与退出 |
| `lib/ssh_bridge.py`、`lib/ssh_recovery.py` | 临时 SSH 身份、回环端口和重连 |
| `lib/metrics.py`、`lib/monitor.py` | 远端采样、本机监控和已有会话回退 |
| `tests/test_monitor.py` | 采样计算、复用连接、无实例和退出保护 |
| `install.sh` | 安装本地启动器、软链接和 PATH |
| `tests/test_cli.py` | 假 HOME 和模拟命令，验证安装、帮助、选项、复用与关机 |
| `tests/test_vllm.py` | 检查远端代码、思考参数、模型清单、缓存复制和损坏检测 |
| `.claude/skills/verify-cogpu/` | 像用户一样操作安装好的命令，不申请显卡 |
| `docs/` | 安装、用法、故障排查、架构和实测记录 |

`.gitignore` 默认忽略新文件，只放行列出的源代码和文档。添加新模块时显式更新允许列表。不要用强制添加绕过密钥、模型权重、日志或临时文件检查。

## 提交与测试

[GitHub Actions](../../.github/workflows/test.yml) 在每次推送和 PR 时运行。macOS、Ubuntu 和 Windows 全部通过后，必需的 `test` 检查才通过。Windows 会在空白用户配置下安装 npm 压缩包，用模拟工具完成一次聊天。真实登录、显卡分配和长时间网络稳定性需要另行验证。

在 PowerShell 中运行 Windows 离线测试。

```powershell
node --test tests/windows.test.cjs
python -B -X utf8 -m unittest tests.test_windows_e2e tests.test_ssh_recovery
```

`main` 通过 PR 合并。使用小范围分支和英文提交信息。在工作树中运行下列命令，不会分配真实 GPU。测试需要本机可绑定临时回环端口。

```sh
bash -n bin/cogpu
bash -n install.sh
shellcheck -S warning bin/cogpu install.sh
python3 -B -m unittest discover -s tests -v
./bin/cogpu --help
./bin/cogpu --gpu
git diff --check
git diff --cached --check
git diff --cached | gitleaks stdin --redact --no-banner
```

修改远端代码时注意本机 Python、Colab Python 和独立工作进程三个解析层。先验证本地测试，再做最小的真实验证，记录哪些步骤只是模拟。不要将真实账号凭据放进测试或 CI。

## 真实验收清单

真实验收消耗计算单位，请先确认预算和数据授权。使用无敏感文件的目录，按 [上手指南](getting-started.md) 操作。

- [ ] `--help`、单独的 `--gpu` 和无效参数不会申请显卡。
- [ ] 在没有活动会话时运行 `--wait --no-drive`，记录实际型号、费率、等卡和准备时间。
- [ ] 验证 SSH 转发只绑定回环，能流式收到正文和结束标记。断线重连不能接管另一台同名机器。
- [ ] 正常退出后重新连接，检查模型是否复用。确认自动关机或手动 `--stop` 后会话消失。
- [ ] 若变更涉及云盘，用专用测试目录验证首次保存、同步成功提示、在另一台机器恢复和中断后的错误处理。不得清除其他数据。
- [ ] 记录工具定义数量、输入长度和计时口径即可。不要保存未经处理的输入内容和隐私信息。

---

[← 隐私与安全](../../docs/zh-CN/security.md)
