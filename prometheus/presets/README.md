# 公网探测预设

在项目根目录执行。使用 uv 管理 Python 3.9+ 环境和 PyYAML。预览、生成文件本身不会发起探测。运行中的 Prometheus 会自动发现写入目标目录的文件，应用前请确认目标在允许的探测范围内。

| 预设 | 公网 Ping 与 DNS | HTTPS HEAD |
| --- | --- | --- |
| basic | Cloudflare、Quad9 | 无 |
| china | 阿里、腾讯 | 百度、腾讯 |
| global | Cloudflare、Google | Cloudflare、Google |
| developer | 无 | GitHub、npm 注册表、PyPI |
| none | 禁用所有预设 | 保留个人目标 |

默认每 30 秒 Ping，每 60 秒查询 DNS，每 5 分钟发送 HTTPS HEAD。上游限跳探测每 60 秒执行，需要[单独安装](../../docs/deployment.md#可选的外网质量监测)。第三方站点可能限制请求或不支持 HEAD。返回 403、429 时请暂停对应预设并核对服务方要求。

```sh
# 预览组合结果
uv run --locked scripts/network-presets.py basic china developer
# 应用完整选择，再次执行会替换上次的预设组合
uv run --locked scripts/network-presets.py --apply basic china developer
# 仅保留个人配置
uv run --locked scripts/network-presets.py --apply none
```

仅在首次运行 scripts/deploy.sh 且没有 .env、本机目标或网络清单时自动启用 basic。直接运行 docker compose 不会生成预设。部署脚本会记住上次选择，包括 none。备份时保留 prometheus/targets/network-presets.local.yml，避免手工修改生成文件。

## 个人覆盖

以探测模块和完整目标字符串去重。个人文件优先，预设之间按参数从左到右取首项。个人文件之间有重复则停止生成。要改变某个目标的周期，可在 prometheus/targets/network.local.yml 中添加完整目标组。

```yaml
- targets:
    - "1.1.1.1"
  labels:
    module: ping
    scope: internet
    __scrape_interval__: "2m"
```

修改个人目标后运行 `uv run --locked scripts/network-presets.py --refresh` 重新去重。其他自定义目标可放入 network-名称.local.yml。每次部署也会刷新。新目标优先在离线副本中组合后再上线，避免短暂重复探测。

基础预设提供连通性与 DNS 数据。要启用完整的故障分类，还需配置 scope 为 lan 的本地网关并提供至少两个 domestic HTTPS 目标，例如启用 china。国际和开发服务探测不参与国内出口中断判定。在「互联网服务质量」查看开发站点的分阶段耗时及响应码。单个站点不可达不代表整个网络不可用。
