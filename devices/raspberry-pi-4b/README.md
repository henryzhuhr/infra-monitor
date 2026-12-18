# Raspberry Pi 4B

在监控端项目根目录启用专属仪表盘。已有 Compose 覆盖文件时只合并 Grafana 挂载项。多台树莓派共用同一份面板，按主机选择。

```sh
ln -s devices/raspberry-pi-4b/compose.yaml compose.override.yaml
```

在采集端安装 vcgencmd 并启用 cron，确认固件命令可用。先审查以 root 运行的采集脚本，再从项目根目录执行下列命令。更新脚本时重复执行。

```sh
sudo install -m 755 devices/raspberry-pi-4b/collector.sh /usr/local/sbin/infra-pi-health
sudo /usr/local/sbin/infra-pi-health
sudo install -m 644 devices/raspberry-pi-4b/collector.cron /etc/cron.d/infra-pi-health
```

监控端与采集端同机时使用本目录 targets.yml.example 作为 prometheus/targets/hosts.local.yml。远程采集时填写实际 Node Exporter 地址，并让其 textfile 采集器读取宿主机 /run/infra-monitor。请勿重复注册同一地址。启动步骤见[部署说明](../../docs/deployment.md)。

采样年龄超过 150 秒时检查 cron、/dev/vcio 和采集目录权限。短于采样周期的事件可能漏采。

## 传感器

「树莓派 4B · 设备健康」按分钟显示固件与内核指标。温度图按所选时间范围列出 SoC 和 PMIC 的最近值、最低值、平均值和最高值。PMIC 是电源管理芯片。供电轨电压无法反映 USB 输入电压或整机功耗。

CPU 各核心频率来自内核调频策略，arm 是固件实测时钟。V3D 缓冲区来自内核 debugfs 的 bo_stats，固件预留内存不代表已用显存。多媒体时钟可返回 0 Hz。传感器不可用时保留空缺，检查采集状态及采样年龄。速率使用 5 分钟窗口，新指标至少需要两个采样点。物理网卡计数来自宿主机，链路协商速率不代表宽带速度。
