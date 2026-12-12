# Security

Use [private vulnerability reporting](https://github.com/zhentong98/cogpu/security/advisories/new) for security issues. Never post raw logs, SSH keys, authorization links, session headers or conversation data. Only use trusted runtimes. Model inputs leave your Mac and Drive authorization may grant the VM access to unrelated files. Check all sessions before shutting down. The launcher manages the reserved names listed in the [README](README.md).

# 隐私与安全

[首页](README.md) · [数据走向](docs/architecture.md) · [故障排查](docs/troubleshooting.md)

## 启动前

- 先在空目录里测试。Claude Code 可能自动附带系统提示、工具定义、项目说明、插件和文件内容。确认项目允许将这些信息发送给 Google 托管的 Colab 运行时。不要把密码、凭据、客户资料或不应离开本机的内容放进请求。
- 默认不挂载云盘，模型推理仍在远端进行。使用 `--drive` 授权挂载时，运行时可能访问已获授权的其他文件。请自行核对授权页的账号和范围。
- 只在可信的个人运行时使用。脚本会接管使用保留名称的既有会话并可能在结束后关机。不要复用其他人创建的会话。
- 远端会下载软件和模型。模型快照、llama.cpp 和 vLLM 构建已固定，其他依赖和 Colab 基础环境不完全固定。请检查第三方许可、账号规则和使用成本。

## 连接与本地数据

- SSH 只监听本机回环地址。它保护传输过程，但不会使 Colab 变成本地离线模型。Google 托管的机器仍会处理请求。当前没有开放公网模型地址。
- 每次运行生成临时 SSH 密钥和随机请求头。私钥留在 Mac；Colab CLI 接收公钥。首次连接信任当前会话的主机密钥，后续重连在本次临时目录里校验。不要分享 `/tmp/cogpu.*` 里的内容。正常退出会尝试移除它们，强制结束进程后可能有残留。
- `ANTHROPIC_BASE_URL`、认证占位值、临时请求头及本机代理例外只传给本次 Claude 子进程。不要把它们粘贴到 shell 配置。受信任的本地用户、插件或子进程仍可能看到这些信息。
- Google 登录凭据由 Colab CLI 管理。Colab CLI 自己的执行历史、终端滚屏、远端日志和 Claude 的会话记录不属于本工具的清理范围。执行历史可能有临时请求头、账号、运行时标识或授权链接。

## 如果资料被误发

停止受影响的会话，核对 `colab sessions` 和 `colab usage`。若泄漏长期密钥或授权令牌，到相应服务撤销或轮换。不要仅依赖删除截图或提交记录。

报告问题时只提供必要的版本、显卡、步骤、用时、状态码和经过删减的错误信息。不要公开原始日志、浏览器授权地址、完整提示词或请求体。涉及凭据或漏洞时，请通过私密渠道联系维护者。仓库未配置私密报告渠道时，不要在公开 Issue 中贴敏感细节。
