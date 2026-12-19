# 家庭出口对照探测

在树莓派上使用独立 Compose 项目。主监控栈需要已经运行。默认 Docker 网络为 `home-monitor_default`，如有不同请设置 `MONITOR_NETWORK`。容器以宿主机配置文件所有者身份运行，默认 UID 与 GID 均为 1000。

从仓库根目录运行以下命令。将 `MIHOMO_SOURCE` 设为可信配置的路径，先确认主节点下标（从 0 开始）。生成器只导出选定的 Hysteria2 节点。不要把原始配置复制到树莓派。若原文件在另一台电脑上，请在原机执行第一条 Python 命令，通过 SSH 将标准输出直接写入远端权限为 600 的配置文件。

```sh
set -eu
umask 077
mkdir -p local/egress
python3 scripts/egress/configure.py "$MIHOMO_SOURCE" 0 >local/egress/config.yaml
python3 scripts/egress/configure.py prometheus/targets/network.local.yml >local/egress/targets.json
export EGRESS_UID=$(id -u)
export EGRESS_GID=$(id -g)
docker compose -f scripts/egress/compose.yaml up -d --force-recreate
printf '%s\n' '- targets: [egress-monitor:9187]' >prometheus/targets/egress.local.yml
```

首次部署更新后的 Prometheus 配置时，先执行 `./scripts/check.sh --promtool`，通过后用 `docker compose kill -s HUP prometheus` 重载。更新目标或主节点后重新生成对应文件并重建这两个容器。停用时先移走专用发现文件，再执行 `docker compose -f scripts/egress/compose.yaml down`。

默认每 5 分钟对清单内的 wan_https 目标成对执行 HTTPS HEAD，校验证书，不跟随重定向。DIRECT 直接连接，SG 强制经回环代理。没有备用节点、自动切换、控制端口或宿主机端口。仅供观察树莓派的访问体验。耗时包括 DNS、连接和 TLS，代理路径还包含建立代理隧道的时间。HTTP 2xx 和 3xx 记为可用，0 表示未收到 HTTP 响应。Grafana「网络质量」展示最近一轮结果，超过对应周期加 120 秒的样本隐藏。Prometheus 抓取同一轮期间，历史曲线会重复该值。

## 可选服务矩阵

核对并授权 [服务列表](services.json) 后，在生成 targets.json 时添加 `--services`。保留已有站点的请求路径，Google 搜索使用独立路径。仅重建探测容器即可更新清单。基础网络每分钟探测，开发和 AI 服务每 3 分钟探测，其他每 5 分钟探测。默认不启用扩展列表。

绿色表示 2xx 或 3xx 响应，耗时达到 1.5 秒时变黄。橙色为 HTTP 4xx，红色为 5xx 或连接失败。推荐仅比较最近一轮成功响应的耗时，不会更改代理选择。探测无需账户，不验证登录、内容播放、API 调用或地区权限。
