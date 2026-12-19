# macOS 本机监控

Mac 在宿主机上通过 uv 和 psutil 采集，使用 system_profiler 补充电池信息。容器只读挂载专用指标目录。请勿将个人目录作为挂载源。Swap、启动时间或电池信息不可用时省略对应指标。CPU 为一秒采样，网络速率汇总各接口，可能包含虚拟接口流量。

## 隔离测试

在项目根目录运行以下命令。需要 uv、Python 3.9+ 和 Docker Compose。首次运行会下载依赖和镜像。测试仅监听回环地址，使用临时 Prometheus 存储，不加载项目中的真实目标。

```sh
export MAC_METRICS_DIR="$HOME/Library/Caches/infra-monitor/metrics"
uv run devices/macos/collector.py --output "$MAC_METRICS_DIR/mac.prom"
docker compose -p infra-mac-check -f devices/macos/compose.yaml up -d
sleep 20
uv run devices/macos/collector.py --output "$MAC_METRICS_DIR/mac.prom"
sleep 20
python3 devices/macos/check.py
```

[导出指标](http://127.0.0.1:19100/metrics) · [本机 Prometheus](http://127.0.0.1:19090/)

仪表盘仅展示五分钟内更新过的快照。网络速率需要至少两次抓取。停止测试会清空临时 Prometheus 数据，宿主机保留最后一份快照。

```sh
docker compose -p infra-mac-check -f devices/macos/compose.yaml down
```

## 可选的周期采集

先完成一次手动采集以缓存依赖。以下命令仅设置用户登录后每 120 秒刷新快照，容器需要另行运行。移动仓库或切换到缺少采集器的分支会使任务失效。

```sh
agent="$HOME/Library/LaunchAgents/local.infra-monitor.macos.plist"
mkdir -p "$HOME/Library/LaunchAgents"
python3 devices/macos/launch_agent.py > "$agent"
launchctl bootstrap "gui/$(id -u)" "$agent"
```

停用时运行 `launchctl bootout "gui/$(id -u)" "$agent"` 并移走该 plist。

## 监控中心

主 Compose 已挂载 macOS 仪表盘。独立的 macos 任务读取 prometheus/targets/macos*.local.yml，不使用 node 任务的离线告警。默认没有目标。示例见 targets.yml.example。远端监控中心不能直接访问 Mac 的回环端口，仅在已有授权的私有连接可用时填入可达地址。不要把示例地址直接加入监控。

## Stats 上报（实验性）

Stats Fork 的 `codex/infra-monitor-export` 分支支持可选上报。接收端仅绑定回环地址，使用环境变量设置随机令牌后启动。

```sh
export STATS_TOKEN="$(openssl rand -hex 32)"
export STATS_DEVICE=macbook
python3 devices/macos/receiver.py
```

在 Stats 用户的 `~/Library/Application Support/Stats/infra-monitor.json` 中配置 JSON，文件权限设为 600。示例地址仅适用于同机测试。

```json
{"endpoint":"http://127.0.0.1:19201/ingest","token":"替换为接收端令牌"}
```

Stats 每种已启用且实际产生读数的 Reader 最多每 120 秒上报一次。删除配置文件即可停止后续上报。温度 Reader 可能仅在相关界面活跃时运行。跨主机请通过已有授权的私有网络和 HTTPS 反向代理转发到接收端，避免直接开放接收端端口。令牌不得提交到 Git。

在中心 Prometheus 配置的 scrape_configs 下添加以下任务，按实际容器网络调整地址。接收端若运行在宿主机，需要通过受保护的容器可达入口提供 metrics。默认回环地址不能由其他容器直接访问。

```yaml
- job_name: macos
  static_configs:
    - targets: ["接收端的内部地址:19201"]
```

接收端保留内存中的最新值，超过 5 分钟停止导出对应指标。重启后等待下一次上报。当前版本每个接收进程对应一个设备。Stats 上报覆盖 CPU、内存、电池、根磁盘可用空间及可用的 CPU 温度。网络速率面板需要独立采集器的数据。

### 多台 MacBook

接收器可通过 `STATS_REGISTRY` 指定仅管理员可读的 JSON 文件。每台设备分配独立随机令牌和稳定 ID，令牌作为认证凭据，不使用设备型号作为身份。示例结构如下。

```json
{
  "replace-with-first-random-token": {"id":"macbook-air-1","model":"MacBook Air"},
  "replace-with-second-random-token": {"id":"macbook-pro-1","model":"MacBook Pro"}
}
```

将各自令牌配置到对应 Stats。新版 Stats 自动发送型号，接收端使用该信息更新显示名称。接收端仅在收到授权设备数据后显示设备，删除令牌立即撤销后续上报。挂载单个注册文件的容器中，替换文件后需重新创建容器以更新挂载。

指标超过 5 分钟未更新会停止展示，设备选择列表保留最近 24 小时上报过的设备。Grafana 查询变量在加载或时间范围变化时刷新，重新加载仪表盘可立即发现新设备。历史数据按 Prometheus 保留策略保存。

现有 SSH 转发适用于可访问树莓派的网络。外出使用需要另行配置可达的受保护连接。

### 每台设备独立仪表盘

`provision.py` 使用授权注册表和接收端数据创建仪表盘。设备 ID 的哈希决定固定 UID。离线时保留页面，注册表中移除设备后才删除该设备的受管仪表盘。历史指标仍由 Prometheus 保留策略管理。

部署在监控中心时，将 `provision.py`、`compact.py`、`thresholds.json` 和 `dashboard.json` 放在包含 `devices.json` 的 `~/infra-stats` 目录。脚本需要访问本机接收端、Grafana 和 Docker。可用 cron 每分钟执行一次，并通过 flock 防止重复运行。注册表变更会在下一轮生效。首次接入仍需为设备分配令牌和 ID。

### 批量上报

二开 Stats 默认使用 infra-monitor HTTP JSON 格式，每 120 秒发送一次样本。
配置中可设置 `"format":"http-json"` 使用通用 JSON 信封。样本包含采集时间、
Reader 名称、数值字段和兼容旧版的指标映射。进程列表、地址等文本信息默认排除。

失败后采用带随机抖动的指数退避，最长基础间隔 600 秒。缓存保留最近
30 分钟，最多 10000 条样本，保存在内存中。应用退出后缓存消失。

接收器可将各 Reader 最近的数值字段导出为 `macos_stats_value`。
Prometheus 抓取链路保存兼容面板使用的最新快照；传感器则经单独的
OTLP 管道批量写入 Prometheus remote-write 接口，保留 Stats 的原始采样时间。
同一设备、传感器和时间戳的重试会去重。Grafana 按 Stats 的传感器类型、分组和单位
生成历史趋势图，查询时排除旧抓取链路的重复数据。

### OpenTelemetry 接入

主 Compose 包含 Collector，接收 OTLP/HTTP 指标并通过 Prometheus exporter
供现有 Prometheus 抓取。Linux、Jetson 和树莓派继续使用原有 exporter 和
file discovery。无需在 Mac 上安装 Collector。

Mac 的认证网关使用可选的 `mac-otlp` profile。先在监控中心创建
`local/otel-devices.json`，每台授权设备使用独立随机令牌和唯一 ID。
文件须允许容器的 UID 65534 读取，并限制宿主机上的访问权限。以下仅为格式示例。

```json
{
  "replace-with-random-token": {"id":"macbook-air-1","model":"MacBook Air"}
}
```

```sh
docker compose --profile mac-otlp up -d
```

在 Stats 数据上报页面选择 OpenTelemetry，填写可达网关的
`/v1/metrics` 完整地址及对应令牌。网关默认仅绑定监控中心回环地址，
需要已有授权的私有连接或 SSH 转发。公网接入须另行配置受保护的 HTTPS
入口。不要直接暴露 Collector 的 4318 或 8889 端口。

网关绑定注册身份，接受最大 64 MiB 的 JSON 请求；普通 Stats 指标为兼容面板转发最新快照，
传感器保留批次中的全部采样点。Collector 将传感器样本通过 Prometheus remote-write
写入 TSDB，Grafana 可按分组查看变化趋势。设备离线超过五分钟后快照停止显示，恢复上报后
自动继续写入历史数据。

设备仪表盘生成脚本默认从本机旧接收器和 Collector 的回环指标端口
18889 发现设备。可通过 `INFRA_STATS_OTEL_METRICS_URL` 修改 Collector 指标地址，
或通过 `INFRA_STATS_PROMETHEUS_URL` 使用 Prometheus 查询。
注册表中的设备 ID 应与网关注册表一致。
