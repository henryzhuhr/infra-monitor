# 贡献指南

欢迎提交 Issue 和 Pull Request。报告问题时请附上版本、复现步骤、预期行为和实际结果。请先移除日志及截图中的凭据、地址和设备信息。

## 准备开发环境

安装 Git、uv、ShellCheck 和 Ruby。配置预检还需要 Docker Compose 插件。在仓库根目录运行以下命令，uv 会按 `uv.lock` 创建项目虚拟环境并安装依赖。

```sh
uv sync --locked
```

使用 `uv add 包名` 添加运行依赖，使用 `uv add --dev 包名` 添加开发工具。依赖变更时一并提交 `pyproject.toml` 和 `uv.lock`。

## 本地检查

```sh
uv run --locked ./scripts/lint.sh
uv run --locked python -m unittest discover -s tests
uv run --locked scripts/infra.py check --config examples/network
```

检查脚本使用 yamllint 校验 YAML（含工作流和示例配置）、ShellCheck 检查 Shell、Ruff 检查 Python，并检查 Ruby 语法。YAML 使用两空格缩进，警告也会使检查失败。

修改监控配置后运行 `./scripts/check.sh`。如果 Docker 引擎可用，再运行 `./scripts/check.sh --promtool` 验证 Prometheus 配置。

启用 [CI 工作流](.github/workflows/ci.yml) 后，GitHub Actions 会在提交拉取请求、推送到 `main`、推送 `v*` 标签或手动触发时运行检查和独立部署验收。

## 提交变更

从最新的 `main` 创建短期分支，每个 PR 聚焦一个目标。提交标题采用带 Emoji 的 Conventional Commits，例如 `📝 docs: 补充部署说明`。在 PR 中说明变更、验证结果和兼容性影响，详见[分支与版本管理](docs/releases.md)。

请使用示例配置和模拟数据，避免提交真实设备清单、私有拓扑、凭据或运行数据。
