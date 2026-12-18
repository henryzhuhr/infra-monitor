# Jetson 设备健康

适用于具有 Tegra sysfs 接口的 Jetson Orin Nano。采集器仅依赖 Python 3.9+ 和用户级 systemd。按请求读取内核数据，历史由中心 Prometheus 保存。无需安装 Docker 或常驻运行 tegrastats。

在目标用户目录下将本目录放到 `~/infra-monitor/devices/jetson`，在 `~/.config/infra-jetson.env` 分两行设置 LISTEN_IP（设备局域网 IPv4）和 COLLECTOR_IP（采集端 IPv4）。仅用于可信局域网，HTTP 明文，按来源地址过滤。启动前确认 9100 端口空闲。

```bash
mkdir -p ~/.config/systemd/user
cp ~/infra-monitor/devices/jetson/infra-jetson.service ~/.config/systemd/user/
systemctl --user daemon-reload
systemctl --user start infra-jetson
systemctl --user status infra-jetson
```

在中心 hosts.local.yml 新增目标组，端口使用 9100，labels 设置 device 为 jetson、__scrape_interval__ 为 "15s"。从中心检查 /metrics 和设备健康面板。先对比 vmstat、可用内存、温度及采集开销。确认稳定后执行 `loginctl enable-linger "$USER"` 和 `systemctl --user enable infra-jetson`。前者会让该用户的服务在退出登录后继续运行。

每三秒最多读取一次。内存上限和 CPU 配额取决于系统委派的 cgroup 控制器。GPU 负载为采样瞬时值，短峰值可能漏采。未上报的温区不补零。交换、负载和 I/O 等待用于辅助判断压力，不能替代内核 PSI。遇到资源争用，执行 `systemctl --user disable --now infra-jetson` 并移除对应目标和拓扑节点。
