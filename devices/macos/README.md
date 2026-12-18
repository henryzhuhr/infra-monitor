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
