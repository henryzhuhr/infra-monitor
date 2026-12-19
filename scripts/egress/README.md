# 家庭出口质量对比

在运行监控栈的 Linux 主机（例如树莓派）上启动独立的 Mihomo 和探测容器。同一台主机对同一 HTTPS 地址分别发起直连和代理请求，Grafana 展示两条路径的耗时与失败历史。结果反映探测主机的访问体验，无法代表每台终端的 Wi-Fi 质量。

**当前支持直连加一个代理节点。** 使用自己的 Clash / Mihomo 本地 YAML，节点须直接列在顶层 `proxies` 中，类型为 `hysteria2`，并启用证书校验。只有订阅地址或 `proxy-providers` 时，请先用自己的客户端导出包含节点的 YAML。暂不支持直接导入订阅、分享链接、已有 HTTP/SOCKS5 代理或多节点轮询。没有兼容节点可以跳过本模块，主监控栈仍可独立使用。

> 当前代理标签固定为 `SG`，看板写作「新加坡主节点」。选用其他地区的节点也会显示这个名称。切换节点后历史仍归入同一条 SG 序列，请记录切换时间。

## 1. 准备环境

以下命令从仓库根目录执行。先按[部署文档](../../docs/deployment.md)启动主栈，确认 Prometheus、Grafana 和 Business Charts 插件已就绪。需要 Docker Compose v2、Python 3 和 PyYAML。建议在独立终端运行，命令失败时会退出该终端的 Shell。

```sh
set -eu
umask 077
mkdir -p local/egress
python3 -m venv local/egress/venv
. local/egress/venv/bin/activate
python3 -m pip install PyYAML
docker compose ps
docker inspect "$(docker compose ps -q prometheus)" --format '{{range $name, $_ := .NetworkSettings.Networks}}{{println $name}}{{end}}'
```

记下 Prometheus 所在的 Docker 网络。若主栈使用了自定义项目名，请对主栈命令沿用原来的项目名。

## 2. 从自己的配置中选择节点

在持有 YAML 的电脑上执行。将路径改为自己的文件。下列命令仅列出序号、名称和协议，序号从 0 开始，按原文件顺序计算。

```sh
export MIHOMO_SOURCE="$HOME/Downloads/clash.yaml"
python3 - "$MIHOMO_SOURCE" <<'PY'
import sys, yaml
with open(sys.argv[1]) as source:
    for i, node in enumerate(yaml.safe_load(source).get('proxies', [])):
        print(i, node.get('name'), node.get('type'))
PY
```

将下面的 0 改为选中的序号。生成器只提取该节点的部分连接字段，忽略原来的策略组、分流规则和备用节点。生成文件含明文凭据，请勿打印、提交或分享。

```sh
NODE_INDEX=0
umask 077
mkdir -p local/egress
python3 scripts/egress/configure.py "$MIHOMO_SOURCE" "$NODE_INDEX" > local/egress/config.next &&
  mv local/egress/config.next local/egress/config.yaml
```

如果 YAML 在 Mac 上，请在 Mac 的项目目录准备 Python 和 PyYAML，完成上面的生成步骤。只传输生成文件到已准备好目录的监控主机。替换 SSH 别名及远端项目路径。

```sh
ssh monitor-host 'cd ~/infra-monitor && umask 077 && cat > local/egress/config.next && mv local/egress/config.next local/egress/config.yaml' < local/egress/config.yaml
```

## 3. 选择探测目标

在监控主机上创建 `local/egress/sites.yml`。以下仅为格式示例，请替换为获授权的 HTTPS 地址。每个主机名只出现一次，仅支持默认 443 端口，不能带账号、查询参数或片段。

```yaml
- targets: ["https://example.org/health"]
  labels: {module: wan_https, scope: public}
```

```sh
python3 scripts/egress/configure.py local/egress/sites.yml > local/egress/targets.next &&
  mv local/egress/targets.next local/egress/targets.json
```

也可以将输入换成已有的 `prometheus/targets/network.local.yml`。至少需要一组 `wan_https`，仅包含 ping 和 ssh 的示例文件无法生成目标。默认每 5 分钟探测，服务名取主机名。

**可选扩展清单**。若要显示 Apple、Google、微软等分组，先逐项核对并授权[服务列表](services.json)，再在生成目标的命令中加上 `--services`（放在重定向符之前）。这会额外访问列表中的站点。清单按站点指定 1、3 或 5 分钟的基准周期。

**错峰探测**。首次在前 60 秒随机安排，每次重新抽取间隔。三档计划间隔分别为 60～66、162～198、270～300 秒。同一站点的直连和代理成对发起，每秒最多启动一对，最多四对同时在途。繁忙时顺延，失败不立即重试。看板刷新不会触发探测。抖动用于分散负载，无法保证符合特定云服务商的使用要求。

## 4. 启动并接入 Prometheus

将网络名替换为第 1 步查到的值。每次新开终端重建容器时都要重新设置这三个变量。运行用户须能读取生成的两个文件。

```sh
export MONITOR_NETWORK=home-monitor_default
export EGRESS_UID=$(id -u)
export EGRESS_GID=$(id -g)
chmod 600 local/egress/config.yaml local/egress/targets.json
docker compose -f scripts/egress/compose.yaml config -q
docker compose -f scripts/egress/compose.yaml up -d --force-recreate
docker compose -f scripts/egress/compose.yaml ps
printf '%s\n' '- targets: [egress-monitor:9187]' > prometheus/targets/egress.local.yml
```

主栈已加载 `egress` 任务时，Prometheus 会自动发现目标。旧部署首次引入该任务时，更新主栈配置后执行以下命令。

```sh
./scripts/check.sh --promtool && docker compose kill -s HUP prometheus
```

代理仅监听共享容器网络空间的回环端口 17890，无需开放宿主机端口、修改网关或设置系统代理。代理失败时不会切换到备用节点。

## 5. 验证并查看历史

等待首轮探测和抓取完成，在 Grafana Explore 中选择 Prometheus，依次查询：

| PromQL | 预期结果 |
| --- | --- |
| `up{job="egress"}` | 1 表示 Prometheus 能抓取探测器 |
| `count by (route) (egress_success and (egress_valid_until_seconds > time()))` | DIRECT 和 SG 各有一组，数值为有效目标数 |
| `egress_http_status{service="example.org"}` | 换成实际服务名，比较两条路径的 HTTP 状态码 |

打开 **01 · 网络监控 → 02 · 网络质量 → 出口质量矩阵**。点击服务行，进入 **03 · 故障复盘**。顶部「出口服务」自动选中该服务，沿用原时间范围。第一个面板上方是成功请求耗时，下方是两条状态时间线，悬停或点按同一时刻可查看两条路径的结果。后续面板展示全网故障信息。

探测使用 HTTPS HEAD，校验证书且不跟随重定向。耗时含 DNS、连接和 TLS，代理路径另含隧道建立时间。2xx、3xx 视为成功，达到 1.5 秒标黄。4xx 标橙，5xx 或连接失败标红，灰色表示缺数。状态码 0 表示未收到 HTTP 响应。网站拒绝 HEAD 时即使浏览器可访问也可能返回 405。推荐线路仅比较最近一轮成功响应的耗时，不自动切换。超过探测周期加 120 秒的样本失效，同一轮结果可能被抓取多次。

## 6. 排查、更新与停用

- 生成报错 `Invalid proxy or HTTPS inventory` 时，检查序号、节点类型、证书校验及目标清单格式。不要关闭证书校验。
- `up` 为空时检查发现文件和任务是否加载。值为 0 时检查 Docker 网络名、容器状态及文件权限。
- 只有 SG 失败时，核对所选节点、凭据和主机 UDP 连通性。生成器支持的字段见 [configure.py](configure.py)，依赖额外选项的节点可能无法直接使用。
- 更换节点或目标时，重新生成相应文件并重复第 4 步。修改源文件不会自动同步。

停用时先移走发现文件，再停止独立项目。保留本地配置以便恢复。

```sh
mv prometheus/targets/egress.local.yml local/egress/egress.disabled
docker compose -f scripts/egress/compose.yaml down
```
