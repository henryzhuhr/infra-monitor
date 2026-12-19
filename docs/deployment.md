# 部署与更新

## 命令行入口迁移

升级前检查定时任务、备份和部署脚本。将项目根目录下的 `./scripts/infra` 替换为 `uv run --locked scripts/infra.py`，保留原有参数。从其他目录调用时使用 `uv run --project /path/to/infra-monitor --locked /path/to/infra-monitor/scripts/infra.py`。旧入口已移除。

## 从旧目录迁移

更新前在部署机备份 .env、目标清单和已有仪表盘。使用旧版固定目标文件时，先在旧工作树执行以下命令，避免更新时丢失本地地址。已有同名文件时手动合并。

```sh
for name in hosts network; do
  src="prometheus/targets/$name.yml"
  dst="prometheus/targets/$name.local.yml"
  if [ -f "$src" ] && [ ! -e "$dst" ]; then cp "$src" "$dst"; fi
done
```

保留原 Compose 项目名和卷。更新后按[树莓派说明](../devices/raspberry-pi-4b/README.md)启用已有硬件面板。原有主机地址和标签保持不变即可延续时间序列。网关配置独立于监控项目，不由部署脚本修改。

## 选择目标

全新安装自动生成 .env、本机目标和[基础公网预设](../prometheus/presets/README.md)。已有部署不自动增加目标。可预先从 devices 下的类型模板创建 prometheus/targets/hosts.local.yml。添加设备时可以新建 hosts-名称.local.yml，避免重复注册。按需复制 prometheus/targets/network.yml.example 为同目录 network.local.yml，替换示例地址后启用。无网络目标时探测图为空。

## 独立配置目录

控制端需要 uv、Python 3.9+、Ruby 2.6+ 和 Docker Compose。SSH 部署要求远端已有兼容的项目副本和运行环境，包含 Python 3.9+、PyYAML、Docker Compose、Git 和 OpenSSL。远端不需要 Ruby。项目代码单独更新，工具不执行 git pull。先复制 [examples/network](../examples/network)，替换所有示例地址和域名，再启用探测。

```sh
cp -R examples/network "$HOME/my-infra-config"
uv run --locked scripts/infra.py check --config "$HOME/my-infra-config"
```

目录可放在项目外的本机目录或云盘。支持 hosts.yml、network.yml、topology.yml，兼容同名的 .local.yml。每类只允许一个文件，主机清单必填。网络清单可选，显式写入 [] 可清空主网络清单。使用拓扑时需要网络清单。省略可选文件会保留目标机上的对应配置，其他目标分片和已启用的预设独立维护。提供主机清单的首次部署不会额外启用基础公网预设。

仅传输主机清单、网络清单、生成的 网络拓扑 JSON 和显式选择的设备覆盖文件。不会同步目录中的 .env、证书或其他文件。密码在部署机项目下独立管理。不要将凭据嵌入目标或标签。配置目录内的文件应来自可信来源。

```sh
# 本地部署，也可使用 ./scripts/deploy.sh --config 路径
uv run --locked scripts/infra.py deploy --config "$HOME/my-infra-config"

# 远端路径默认是登录目录下的 infra-monitor。其他目录使用 --remote-dir 指定
uv run --locked scripts/infra.py deploy --config "$HOME/my-infra-config" --host my-server --dry-run
uv run --locked scripts/infra.py deploy --config "$HOME/my-infra-config" --host my-server
uv run --locked scripts/infra.py status --host my-server
uv run --locked scripts/infra.py doctor --host my-server
uv run --locked scripts/infra.py backup --host my-server
uv run --locked scripts/infra.py restore --host my-server --backup-id 备份编号
```

省略 --host 时操作当前项目。check 只检查控制端，deploy --dry-run 将临时上传白名单文件、核对部署目录和服务状态，退出时清理临时目录。需要树莓派仪表盘时在 check 和 deploy 后加 --profile raspberry-pi-4b。已有不同的 Compose 覆盖文件时请自行合并，不会自动替换。

部署和恢复前在部署机 local/backups/ 保存受管配置，目录名即备份编号。范围包括 hosts.local.yml、network.local.yml、network-presets.local.yml、生成的拓扑和 compose.override.yaml。restore 会将这些文件恢复为备份时的状态并重建服务，包括移除当时不存在的受管文件。请只使用自己生成的可信备份。失败时自动恢复部署前的配置文件，容器运行状态仍需通过 status 和 doctor 核实。部署日志见备份目录中的 deploy.log。配置快照不包含密码、其他目标分片和数据卷，完整备份见下文。

## 上线与验证

```sh
./scripts/check.sh
./scripts/deploy.sh
docker compose ps
```

部署脚本校验规则并重建容器，可能短暂中断采样。若使用自定义 .env，先填写强密码。初始密码仅在首次初始化数据库时生效。检查 Grafana 采集状态和主机下拉列表。目标文件变更由 Prometheus 自动发现，替换挂载的面板文件后可重建 Grafana。迁移时单独备份数据卷，停止服务时保留卷。

## 备份与恢复

先按恢复目标选择备份内容。项目不会自动上传数据，也不依赖特定云存储服务。

| 恢复目标 | 需要保存的内容 |
| --- | --- |
| 重建采集配置 | 项目版本、Compose 项目名、`prometheus/targets/*.local.yml`、使用中的 `compose.override.yaml` 和 `local/` 内的部署资料。若配置由外部目录生成，优先备份源文件。 |
| 恢复登录与连接设置 | 单独保管 `.env` 和使用中的凭据。可使用密码管理器或加密备份。 |
| 保留监控历史 | Prometheus 的 `metrics` 数据卷。 |
| 保留 Grafana 用户、偏好和手动创建的仪表盘 | Grafana 的 `grafana-data` 数据卷。仓库内的预置仪表盘可随项目重新部署。 |

### 保存位置

- **本机或外置硬盘**。例如在项目之外建立 `~/Backups/infra-monitor/YYYY-MM-DD/`，按日期保留多个版本。为应对本机磁盘损坏，再留一份副本到独立设备。
- **iCloud Drive、OneDrive 等云存储**。先在本机生成加密归档，再将归档放入云盘同步目录，解密密钥分开保管。若监控服务器没有云盘客户端，可将归档传回个人电脑后同步。同步也可能传播误删，建议保留独立的历史副本。

### 备份和恢复顺序

1. 在部署主机上记录项目版本、Compose 项目名和实际卷名。可用 `docker compose config --volumes` 查看逻辑卷名，再用 `docker volume ls` 核对实际卷名。
2. 若需保留运行数据，安排短暂停机。执行 `docker compose stop grafana prometheus`，用卷备份工具分别归档两个卷并保留文件属主和权限，完成后执行 `docker compose start prometheus grafana`。停机期间会有采样空档。避免让云盘直接同步正在写入的数据库目录。
3. 恢复时先检出对应项目版本，放回私有配置和凭据，核对 Compose 项目名。需要恢复历史数据时，在首次启动前用 `docker compose create` 创建容器和卷，将归档分别还原到对应的空卷。保留现有数据卷，避免覆盖唯一副本。
4. 运行 `./scripts/check.sh` 和 `docker compose up -d`。登录 Grafana，检查目标列表、最新采样和备份日期之前的历史曲线。建议定期在隔离环境试恢复。

## 可选的外网质量监测

在 network.local.yml 中分别配置 ping 的 lan（网关）、internet（至少两个独立公网地址）、dns 的 public_dns，以及 wan_https 的 domestic（至少两个国内 HTTPS URL）和可选的 overseas。每组通过 labels.__scrape_interval__ 指定采样周期，建议 HTTPS 选择允许 HEAD 请求的轻量公开资源，默认间隔 5 分钟。专用模块优先 IPv4。缺少必要目标时故障复盘显示采集不足。更新规则和模块后重新加载 Prometheus 与 Blackbox Exporter。

上游限跳采集需要 Linux、Python 3、允许 ICMP 数据报套接字，以及 Node Exporter 读取 /run/infra-monitor。创建 /etc/infra-wan.env，将 WAN_TARGETS 设置为用双引号包围、空格分隔的 1 到 4 个公网 IPv4 地址。先用相同环境变量执行 python3 scripts/wan/hops.py --check，确认有响应，再安装。

```bash
sudo install -Dm644 scripts/wan/hops.py /usr/local/lib/infra-wan/hops.py
sudo install -m644 scripts/wan/infra-wan.{service,timer} /etc/systemd/system/
sudo systemctl daemon-reload
sudo systemctl start infra-wan.service
sudo systemctl enable --now infra-wan.timer
```

确保开机时创建 /run/infra-monitor 目录。检查 wan_hop_timestamp_seconds 的采样时间。停用时执行 sudo systemctl disable --now infra-wan.timer，并清理该采集器生成的 /run/infra-monitor/wan.prom。

## 从中文仪表盘目录升级

升级前备份原来的 `grafana/dashboards/01 · 网络监控/topology.local.json`（如存在）。将旧版独立拓扑文件移出 Grafana 目录，使用私有配置重新生成 `grafana/dashboards/network/overview.local.json`。请勿直接复用旧版独立拓扑文件。若使用树莓派配置副本，请先对比并合并新版 `devices/raspberry-pi-4b/compose.yaml` 到 `compose.override.yaml`。如需沿用中文文件夹，在启动前按[目录说明](architecture.md)修改 YAML 中的 `folder`。旧部署若已有同名文件夹，升级前请核对其 UID，沿用原 UID 可避免与新配置冲突。

恢复旧树莓派备份时，标准覆盖文件会在内存中迁移到新版挂载路径，原备份保持不变。若旧路径出现在自定义覆盖文件中，恢复会在写入前中止。复制整个备份目录到 `local/backups/` 下未占用的有效备份编号，参考新版树莓派配置合并副本中的 `compose.override.yaml`，保留自定义设置，再用副本编号恢复。

## 通过 OpenTelemetry Collector 采集主机

Linux、Jetson 和树莓派沿用现有 exporter。中心的 Collector 从
`prometheus/targets/hosts*.local.yml` 发现目标，默认每 60 秒抓取，
保留目标的 `__scrape_interval__` 覆盖。Prometheus 每 15 秒从内部端口
8890 读取最新值，保留原有 job、instance 和设备标签。Jetson 的无类型 CPU
指标在 Collector 内临时改名，入库时还原，避免与 Node Exporter 的计数器冲突。

升级时备份 Compose、Collector 和 Prometheus 配置，保留本机覆盖文件与数据卷。
同步 `otel/collector.yaml` 和 Compose 服务，启动 `otel-collector`，
再将 Prometheus 的 node 直采任务替换为 otel_hosts，重启 Prometheus。
等待一个完整采集周期后检查 `up{job="otel_hosts"}` 和 `up{job="node"}`，
分开判断中心采集故障和单台设备离线。回退时恢复原有 node 任务并重启
Prometheus。若 Mac 正使用 OTLP，保留 Collector 的 Mac 管道。

Mac Stats 的传感器批次由 Collector `prometheusremotewrite` exporter 写入
Prometheus 的 `/api/v1/write`，因此中心 Prometheus 需启用
`--web.enable-remote-write-receiver`。这条管道保留 OTLP 样本时间戳；不要将
remote-write 接口或 Collector 接收端口直接暴露到公网。其他快照指标仍由
Prometheus 抓取 Collector 的内部 exporter。

### 0.2.0 首页迁移

备份 Grafana 数据卷和旧首页后，用 `uv run --locked --no-dev ./scripts/deploy.sh` 部署。Compose 挂载 home 目录，首次升级需要重建 Grafana 容器。安装 Business Charts 7.3.0 和 Business Text 6.3.1 需要访问插件源。首页 UID 仍为 infra-overview。

直接运行 Compose 前及设备清单变更后，执行 `uv run --locked --no-dev scripts/render-home.py`。有 Mac 时追加 `--registry /path/to/devices.json`，部署脚本也可通过环境变量 INFRA_MAC_REGISTRY 指定此文件。动态注册环境可在清单同步后定时执行同一命令。生成文件含私有设备标识，禁止提交。回退时恢复上一版 Compose 和首页文件并重建 Grafana。
