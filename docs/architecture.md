# 架构与采样

Grafana 和 Prometheus 共用一套服务。网络探测与设备性能独立配置。Blackbox Exporter 每 15 秒执行 ICMP 或 SSH 横幅探测。Node Exporter 每 60 秒提供主机指标，各设备的专用采集器按需启用。

Prometheus 读取 targets/hosts*.local.yml 和 targets/network*.local.yml。每个主机目标保留 device 类型标签，使用 instance 区分实际主机。Node Exporter 自带的磁盘 device 标签因此保存在 exported_device。通用 Linux 仪表盘可用于所有 Linux 主机，硬件面板按传感器能力筛选主机。

数据保留上限为 30 天或 5 GB，先达到者生效。额外预留 WAL 和运行日志空间。

## 设备温度

按主机和独立传感器展示温度。驱动支持时区分 CPU 插槽、核心和 GPU 编号。共享温区只显示一次，不用零值代替缺失读数。

## Grafana 目录规划

根目录的「00 · 基础设施总览」是默认首页。先看主机在线数、采集异常数和近 5 分钟的网络与服务成功率，再进入对应分类定位问题。

```text
Grafana
├── 00 · 基础设施总览
├── 01 · Network
│   ├── 01 · 网络总览（含可选动态拓扑）
│   ├── 02 · 网络质量（ICMP、宽带、公网、DNS、HTTPS）
│   └── 03 · 故障复盘
├── 02 · Services
│   ├── 服务总览
│   ├── HTTP / HTTPS
│   └── TCP / SSH
└── 03 · Devices
    ├── 设备总览
    ├── Linux · 主机性能
    └── 树莓派 4B · 设备健康（可选）
```

每个分类保留一张总览。详情页顶部用指标卡展示当前状态，下方按主题分组，可展开查看历史趋势。通过顶部导航切换仪表盘时保留所选时间范围。

| 分类 | 总览关注点 | 详情数据来源 |
| --- | --- | --- |
| 网络 | 目标数、当前探测失败数、成功率、平均探测耗时 | ping、dns、wan_https、上游限跳探测 |
| 服务 | 服务目标数、当前探测失败数、成功率、平均探测耗时 | tcp、ssh、http、https |
| 设备 | 主机总数、在线数、采集异常数、最高传感器温度 | Node Exporter 与设备专属采集器 |

### 目录维护

源码目录固定为 `network/`、`services/` 和 `devices/`。容器内的挂载路径固定为英文，首页单独挂载到 `home/`。Grafana 通过 [provisioning 配置](../grafana/provisioning/dashboards/home.yml) 的 `folder` 字段读取显示名。默认使用带排序编号的英文名称。需要中文时，只修改对应的 `folder`，例如 `folder: "01 · 网络监控"`。保持 `folderUid`、`name` 和 `options.path` 不变。修改后重启 Grafana 以重新加载配置。仪表盘和面板标题由 JSON 定义。

首页和分类总览在 `grafana/dashboards/` 维护。设备详情保存在 `devices/<设备类型>/dashboard.json`，由 Compose 挂载到「03 · Devices」。同类型主机共用一张详情页，通过主机选择器切换。新增同类设备时只需配置采集目标，无需按主机复制仪表盘。

### 动态网络拓扑

总览模板位于 `grafana/templates/network-overview.json`。未配置拓扑时部署脚本使用该模板。要嵌入动态拓扑，可用 Ruby 运行 `ruby scripts/render-topology.rb <私有配置目录>`，将 JSON 输出保存到 `grafana/dashboards/network/overview.local.json`。该文件由 Git 忽略。生成器读取同目录的 hosts.yml、network.yml 和 topology.yml，也兼容 .local.yml 后缀。可用 [示例](../examples/network)验证渲染。在一张画布中按角色分列展示网络基础设施、局域网设备和外部 DNS。

- `nodes` 按唯一 ID 索引。每个节点需要 name、role。router、workstation、server 和 monitoring 通过 scope 引用 ping 目标组，或通过 device 引用主机采集目标。可选 ssh 引用单独的服务探测组，dashboard 可指定主机详情 UID。dns 节点通过 scope 和 ping 分别引用 DNS 与 ICMP 目标组。同类目标按清单顺序合并，index 从 0 开始。主机推荐使用 device 和唯一的 hostname 组合定位，避免清单排序改变后跳错设备。hostname 与 index 互斥。SSH 目标可单独指定 ssh_index。
- `edges` 为连线列表，from、to 引用节点 ID。network 表示从网关到局域网设备的蓝色实线，dns 表示从客户端到解析器的紫色连线。只按已确认的系统配置定义依赖，不能从主动探测结果推断实际 DNS 设置。
- 网络拓扑依赖 Business Charts（`volkovlabs-echarts-panel`）。绿点表示成功，红点表示失败，灰点表示无数据。两端主指标正常时显示流光，端点失败时显示红色虚线，缺少数据时显示灰色虚线。连线只表示配置关系和端点状态，不代表实际流量。启用减少动态效果时停止动画。单击设备或指标进入对应详情并沿用时间范围。

### 指标解读

主机在线数依据 Node Exporter 采集状态计算。采集失败时还需检查主机、网络和采集器，才能判断原因。

成功率先按每个目标最近五分钟的有效样本计算，再对目标取平均。采集失败和探测失败分开统计。失败样本数并非独立故障次数，ICMP 探测失败率也不等同于链路丢包率。

DNS 目标填写解析器地址和端口，默认查询 example.org 的 A 记录。HTTP 目标使用完整 URL，https 模块要求 TLS。未配置目标的详情页显示目标数 0。添加探测前先确认目标授权。
