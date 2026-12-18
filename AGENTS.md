# infra-monitor

按设备类型维护通用监控配置。真实部署信息只放在忽略文件中。配置修改后运行 ./scripts/check.sh，有 Docker 引擎时再运行 ./scripts/check.sh --promtool。
不要提交凭据、运行数据或实际设备清单。新增目标先确认授权，仅接入明确指定的主机。部署前核对目标主机与服务状态。删除历史数据、开放公网或修改网关需要单独授权。

## 分支与版本

遵守[分支与版本管理](docs/releases.md)。提交前检查改动范围。发布前核对 VERSION、CHANGELOG.md 和标签，禁止将私有历史带入发布仓库。

## Code language

Use English for logs, errors, CLI help, comments and CI step names. Preserve localized dashboard text and user-provided labels.
