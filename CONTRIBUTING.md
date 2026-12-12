# Contributing

Open a pull request against `main`. Run `python3 -B -m unittest discover -s tests` and `shellcheck -S warning bin/cogpu install.sh`. Tests use temporary directories and loopback sockets. Keep private logs, credentials and model weights out of Git. Use [private reporting](SECURITY.md) for security concerns.

## 维护指南

[首页](README.md) · [实现说明](docs/architecture.md) · [安全说明](SECURITY.md)

## 目录

| 文件 | 修改什么 |
| --- | --- |
| `bin/cogpu` | 命令、显卡分配、进度、内嵌 Colab Python 任务、推理转发和关机逻辑 |
| `lib/chats.py` | 多个 Claude Code 窗口的登记、共享连接与退出 |
| `lib/ssh_bridge.py` | 临时 SSH 身份、回环端口和重连 |
| `lib/metrics.py`、`lib/monitor.py` | 远端采样、本机监控和已有会话回退 |
| `tests/test_monitor.py` | 采样计算、复用连接、无实例和退出保护 |
| `install.sh` | 安装本地启动器、软链接和 PATH |
| `tests/test_cli.py` | 假 HOME 和模拟命令，验证安装、帮助、选项、复用与关机 |
| `tests/test_vllm.py` | 检查远端代码、思考参数、模型清单、缓存复制和损坏检测 |
| `docs/` | 安装、用法、故障排查、架构和实测记录 |

`.gitignore` 默认忽略新文件，只放行列出的源代码和文档。添加新模块时显式更新允许列表。不要用强制添加绕过密钥、模型权重、日志或临时文件检查。

## 提交与测试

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

修改远端代码时注意 Bash、Colab Python 和独立工作进程三个解析层。先验证本地测试，再做最小的真实验证，记录哪些步骤只是模拟。不要将真实账号凭据放进测试或 CI。

## 真实验收清单

真实验收消耗计算单位，请先确认预算和数据授权。使用无敏感文件的目录，按 [上手指南](docs/getting-started.md) 操作。

- [ ] `--help`、单独的 `--gpu` 和无效参数不会申请显卡。
- [ ] 在没有活动会话时运行 `--wait --no-drive`，记录实际型号、费率、等卡和准备时间。
- [ ] 验证 SSH 转发只绑定回环，能流式收到正文和结束标记。断线重连不能接管另一台同名机器。
- [ ] 正常退出后重新连接，检查模型是否复用。确认自动关机或手动 `--stop` 后会话消失。
- [ ] 若变更涉及云盘，用专用测试目录验证首次保存、同步成功提示、在另一台机器恢复和中断后的错误处理。不得清除其他数据。
- [ ] 记录工具定义数量、输入长度和计时口径即可。不要保存未经处理的输入内容和隐私信息。
