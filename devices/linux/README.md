# Linux 主机

适用于运行 Node Exporter 的电脑与服务器。默认采集本机，所有主机共用 Linux 仪表盘，通过主机选择器切换，无需按品牌复制配置。

从本目录 targets.yml.example 复制到项目中的 prometheus/targets/hosts.local.yml，已有文件时追加目标组。远程电脑需安装 Node Exporter，限制采集端口仅允许监控服务器访问。用实际地址替换示例目标，保留 device 标签。不同主机使用不同地址。

仪表盘提供 CPU、负载、内存、压力、磁盘、文件系统和温度。温度依赖 hwmon，压力依赖内核 PSI。驱动不支持的指标可能为空。

## 可选的 Linux 硬件采集

在受信任的局域网中使用。被监控主机安装 Python 3、systemd 和 Node Exporter 1.10.2，将可执行文件放在 `~/infra-monitor/bin/node_exporter`，本目录放在 `~/infra-monitor/devices/linux`。使用普通用户执行以下操作，先替换两个地址。

```bash
mkdir -p ~/.config/systemd/user
printf 'LISTEN_IP=%s\nCOLLECTOR_IP=%s\n' 本机局域网IPv4 监控服务器IPv4 > ~/.config/infra-monitor.env
cp ~/infra-monitor/devices/linux/infra-*.service ~/.config/systemd/user/
loginctl enable-linger "$USER"
systemctl --user daemon-reload
systemctl --user enable --now infra-collector.service
systemctl --user is-active infra-node infra-collector
```

Node Exporter 仅监听回环地址的 19100 端口。采集入口在指定地址的 9100 端口按来源 IP 过滤，仅向监控服务器提供 HTTP /metrics，未启用 TLS。地址变更后更新环境文件、采集目标并重启 infra-collector。更新服务文件后重新复制、daemon-reload 并重启两个服务。启用 linger 会让该用户的服务在退出登录后继续运行。

从监控服务器访问 /metrics，再检查 Grafana 中的主机在线状态。DRM、hwmon、电源、无线信号和散热档位按内核支持情况显示。风扇档位无法换算成 RPM，电池健康度按满充能量除以设计能量计算。PPT 为芯片传感器读数，不能代表整机功耗。
