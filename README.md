# infra-monitor

[![CI](https://github.com/henryzhuhr/infra-monitor/actions/workflows/ci.yml/badge.svg?branch=main)](https://github.com/henryzhuhr/infra-monitor/actions/workflows/ci.yml)
[![Release](https://img.shields.io/github/v/release/henryzhuhr/infra-monitor)](https://github.com/henryzhuhr/infra-monitor/releases/latest)
[![License](https://img.shields.io/github/license/henryzhuhr/infra-monitor)](LICENSE)
[![Docker Compose](https://img.shields.io/badge/Docker-Compose-2496ED?logo=docker&logoColor=white)](#快速开始)
[![Grafana 12.4.2](https://img.shields.io/badge/Grafana-12.4.2-F46800?logo=grafana&logoColor=white)](https://github.com/grafana/grafana)
[![Prometheus v3.5.0](https://img.shields.io/badge/Prometheus-v3.5.0-E6522C?logo=prometheus&logoColor=white)](https://github.com/prometheus/prometheus)

用一台 Linux 主机记录局域网设备、出口链路和在线服务的状态。远程登录失败后，可以沿同一条时间线检查网关、公共 DNS、HTTPS 和主机负载，缩小排查范围。

[快速开始](#快速开始) · [部署指南](docs/deployment.md) · [故障复盘](docs/troubleshooting.md) · [版本与分支](docs/releases.md) · [更新日志](CHANGELOG.md) · [参考项目](#参考项目与依赖) · [开源协议](#开源协议)

| 想了解的问题 | 从这里开始 |
| --- | --- |
| 是主机离线还是外网异常？ | 打开网络故障复盘，比较 LAN、ICMP、DNS 和 HTTPS 的失败时间 |
| 哪个设备接近资源上限？ | 在设备总览对比 CPU、GPU、内存、磁盘和最高温度 |
| 想看某台设备的详情？ | 从 Canvas 网络拓扑点击节点，保留当前时间范围 |
| 换机器如何恢复？ | 备份独立配置目录和数据卷，再按部署指南还原 |

监控中心使用 Docker Compose 运行 Grafana、Prometheus、Blackbox Exporter 和 Node Exporter。默认保留最多 30 天或 5 GB 的指标，先达到的限制生效。

## 仪表盘预览

以下截图由隔离的 Grafana 实例渲染。设备名称、时间范围和所有监控指标均为模拟数据。

![基础设施总览，显示在线主机、采集状态、网络及服务成功率和探测耗时](docs/screenshots/overview.png)

<details>
<summary>Linux 主机性能与温度</summary>

![Linux 主机的 CPU 使用率、温度、内存、存储、核心频率和负载](docs/screenshots/linux-host.png)

</details>

## 快速开始

在 Linux 主机安装 Docker、Compose 插件、OpenSSL、uv 和 Python 3.9+。已有部署先看[迁移说明](docs/deployment.md)。

**首次部署默认会向 Cloudflare 和 Quad9 发起 Ping 和 DNS 探测。** 如只需要本机监控，在部署前运行 `uv run --locked scripts/network-presets.py --apply none`。参阅[公网预设](prometheus/presets/README.md)选择其他目标。

从项目根目录执行以下命令。

```sh
uv sync --locked --no-dev
uv run --locked --no-dev ./scripts/deploy.sh
```

启动后等待首轮采样，打开 [Grafana](http://127.0.0.1:3000)，使用 admin 和本地 .env 中首次生成的密码登录。Grafana 默认只绑定回环地址，远程使用时可通过 SSH 端口转发访问。只启用基础探测时，完整外网归因会显示采集不足，所需目标见[外网监测说明](docs/deployment.md#可选的外网质量监测)。

| 配置 | 说明 |
| --- | --- |
| [Linux 主机](devices/linux/README.md) | 通用电脑和服务器，按主机切换 |
| [Raspberry Pi 4B](devices/raspberry-pi-4b/README.md) | 可选的温度、电压、时钟和供电监测 |
| [Jetson Orin Nano](devices/jetson/README.md) | 轻量采集风扇、芯片温度、功耗和资源压力 |
| [网络探测](prometheus/targets/network.yml.example) | 示例地址仅用于说明，复制后替换为获授权的目标 |

[架构与采样](docs/architecture.md) · [Grafana 目录规划](docs/architecture.md#grafana-目录规划) · [部署与更新](docs/deployment.md) · [故障复盘](docs/troubleshooting.md)

真实地址、域名、凭据、网关规则和本地拓扑保存在版本控制之外。部署专用资料放在 local/，发布时仅打包已审查的项目文件。

## 独立配置与远程部署

需要额外安装 Ruby，远程部署还需要 SSH 和 SCP。用[虚拟网络示例](examples/network)验证配置，不会连接示例设备。

```sh
uv run --locked scripts/infra.py check --config examples/network
uv run --locked scripts/infra.py --help
```

按[独立配置目录说明](docs/deployment.md#独立配置目录)创建自己的清单。支持本地部署、SSH 预检、配置备份和恢复。将个人地址、凭据和生成的拓扑保存在公开项目之外。

## 备份与恢复

可以将私有配置备份到本机的项目目录之外、外置硬盘，或加密后存入 iCloud Drive、OneDrive 等云存储。若要在迁移后继续查看历史曲线，还需备份监控服务器上的数据卷。详见[备份清单与恢复步骤](docs/deployment.md#备份与恢复)。

## 参与贡献

欢迎提交 Issue 和 Pull Request，详见[贡献指南](CONTRIBUTING.md)。

## 参考项目与依赖

设备健康仪表盘参考了 [Stats](https://github.com/exelban/stats) 的指标选择和传感器分组方式，按 CPU、GPU、内存、温度和风扇等类别展示设备状态。

监控栈使用以下开源组件，链接指向各自的上游源码仓库。

| 项目 | 在 infra-monitor 中的用途 |
| --- | --- |
| [Grafana](https://github.com/grafana/grafana) | 展示仪表盘和 Canvas 网络拓扑 |
| [Prometheus](https://github.com/prometheus/prometheus) | 采集、存储和查询时序指标，计算监控规则 |
| [Node Exporter](https://github.com/prometheus/node_exporter) | 提供 Linux 主机指标，通过 textfile 采集器读取自定义指标 |
| [Blackbox Exporter](https://github.com/prometheus/blackbox_exporter) | 执行 ICMP、DNS、TCP 和 HTTP(S) 探测 |

## 开源协议

本项目采用 [MIT License](LICENSE)。使用、修改或分发本项目时，请按协议保留版权声明和许可声明。上述第三方项目及其容器镜像各自适用其上游许可。

## 告警

Prometheus 将告警发送到内部 Alertmanager。默认接收器不发送外部通知，也不发布管理端口。启动后可在 Grafana 的 Explore 中查询 `ALERTS{alertstate="firing"}`，或运行以下命令查看 Alertmanager 当前收到的告警。

```sh
docker compose exec alertmanager amtool --alertmanager.url=http://localhost:9093 alert query
```

[告警规则](prometheus/rules/alerts.yml)覆盖主机指标采集失败、网络探测采集失败、目标探测失败和外网中断。四类异常均需持续 3 小时才触发告警，中途恢复后重新计时。短时异常仍可在 Grafana 复盘。接入通知渠道后，按告警名称和 scope 分组，新组等待 30 秒，组内变化每 5 分钟汇总一次，未变化的持续告警每 24 小时重复提醒一次。

采集失败无法单独证明设备离线。外网中断沿用既有 WAN 诊断，证据不足时不会触发。

如需外部通知，将 [默认配置](alertmanager/alertmanager.yml) 复制到忽略目录 `local/alertmanager.yml`，在该文件中配置接收器及路由，在本地 `.env` 中设置 `ALERTMANAGER_CONFIG=./local/alertmanager.yml`。确保容器用户可读，运行 `./scripts/check.sh --promtool` 校验后再重新创建 Alertmanager 容器。整站断网时外部通知可能无法送达。
