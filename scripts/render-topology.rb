# frozen_string_literal: true

require 'json'
require 'yaml'
require 'uri'

directory = ARGV.fetch(0)
read = lambda do |name|
  paths = ["#{name}.yml", "#{name}.local.yml"].map { |f| File.join(directory, f) }.select { |f| File.file?(f) }
  abort "[ERROR] Provide exactly one configuration file for #{name}" unless paths.size == 1
  YAML.safe_load(File.read(paths.first))
rescue Psych::Exception
  abort "[ERROR] Invalid YAML in #{name}"
end
topology = read.call('topology')
@hosts = read.call('hosts')
@network = read.call('network')
SOURCE = {type: 'prometheus',uid: 'home-prom'}.freeze
ROUTES = {'dns' => 'home-monitor', 'ping' => 'home-monitor', 'ssh' => 'tcp-detail'}.freeze

def target(key, group, mod, index = 0)
  matches = (key == 'device' ? @hosts : @network).select do |g|
    g['labels'][key] == group && g['labels']['module'] == mod
  end
  targets = matches.flat_map { |g| g.fetch('targets') }
  abort "[ERROR] Invalid target index for #{group}" unless index.is_a?(Integer) && index.between?(0, targets.size - 1)
  targets.fetch(index)
end

def link(uid, mod, instance)
  abort '[ERROR] Invalid dashboard UID' unless uid.match?(/\A[a-zA-Z0-9_-]+\z/)
  "/d/#{uid}/_?var-#{mod == 'node' ? 'host' : mod == 'dns' ? 'dns' : 'target'}=#{URI.encode_www_form_component(instance)}"
end

def field(expr)
  ref = "Q#{@queries.length}"
  @queries << {refId: ref,expr: "(#{expr}) or vector(-1)",instant: true,range: false}
  ref
end

def metric(caption, mod, instance, uid = nil)
  host = mod == 'node'
  if host
    success = %Q(up{job="node",instance=#{instance.to_json}})
    # Normalize by observed CPU time, excluding guest time already included in user/nice.
    selector = %Q(job="node",instance=#{instance.to_json})
    busy = %Q(sum(rate(node_cpu_seconds_total{#{selector},mode!~"idle|guest|guest_nice"}[5m])))
    total = %Q(sum(rate(node_cpu_seconds_total{#{selector},mode!~"guest|guest_nice"}[5m])))
    value = "clamp(100 * #{busy} / (#{total} > 0), 0, 100)"
  else
    sel = %Q({job="network",module=#{mod.to_json},instance=#{instance.to_json}})
    success = "probe_success#{sel}"
    value = "1000 * avg(probe_duration_seconds#{sel} and (#{success} == 1))"
  end
  {caption: caption, url: link(uid || ROUTES.fetch(mod),mod,instance),
   status: field("min(#{success})"), value: field(value), unit: host ? '%' : ' ms'}
end

ROLES = {
  'router' => [0,'路由器'],
  'monitoring' => [1,'监控中心'],
  'workstation' => [1,'工作站'],
  'server' => [1,'服务器'],
  'dns' => [2,'公共解析器']
}.freeze
def device(node, key)
  role = node.fetch('role')
  col, caption = ROLES.fetch(role)
  dns = role == 'dns'
  host = node.key?('device')
  mod = dns ? 'dns' : host ? 'node' : 'ping'
  idx = node.fetch('index',0)
  if host && node.key?('hostname')
    abort '[ERROR] Specify either hostname or index, not both' if node.key?('index')
    group = @hosts.select { |g| g['labels']['device'] == node['device'] && g['labels']['hostname'] == node['hostname'] }
    abort "[ERROR] #{key}: hostname must match exactly one host" unless group.size == 1 && group.first['targets'].size == 1
    host_address = group.first['targets'].first
  end
  instance = host ? (host_address || target('device',node['device'],nil,idx)) : target('scope',node.fetch('scope'),mod,idx)
  uid = host ? node.fetch('dashboard','linux-host') : ROUTES.fetch(mod)
  address = host ? caption : dns ? instance.sub(/:53\z/,'') : instance
  main = {'dns'=>'DNS 解析','node'=>'CPU · 5 分钟','ping'=>'ICMP'}[mod]
  metrics = [metric(main,mod,instance,uid)]
  if dns
    ping = @network.any? { |g| g['labels']['scope']==node.fetch('ping') && g['labels']['module']=='ping' && g['targets'].include?(address) }
    abort "[ERROR] #{node['name']}: no matching ICMP target" unless ping
    metrics << metric('ICMP','ping',address)
  elsif node['ssh']
    ssh = target('scope',node['ssh'],'ssh',node.fetch('ssh_index',idx))
    abort '[ERROR] SSH address does not match the device address' unless host || ssh.start_with?("#{instance}:")
    metrics << metric('SSH 握手','ssh',ssh)
  end
  {id: key, name: node.fetch('name'), address: address, col: col, metrics: metrics}
end

nodes = topology.fetch('nodes')
edges = topology.fetch('edges')
@queries = []
cards = {}
nodes.each do |id,node|
  abort '[ERROR] Node IDs may contain only letters, digits and hyphens' unless id.to_s.match?(/\A[a-zA-Z0-9-]+\z/)
  role = ROLES[node['role']]
  abort "[ERROR] Invalid role for node #{id}" unless role
  cards[id] = device(node,id)
end
abort '[ERROR] Topology cannot be empty' if cards.empty?
edges.each do |edge|
  from,to,kind = edge.values_at('from','to','type')
  abort "[ERROR] Connection references an unknown node: #{from} / #{to}" unless cards[from] && cards[to]
  dns = kind == 'dns'
  abort '[ERROR] Connection type must be network or dns' unless dns || kind == 'network'
  abort '[ERROR] DNS dependencies must point to a resolver' if dns && nodes[to]['role'] != 'dns'
  abort '[ERROR] Cannot connect nodes in the same column' if cards[from][:col] == cards[to][:col]
end
config = JSON.generate([cards.values.sort_by { |c| c[:col] },edges]).gsub('$') { '\u0024' }
code = "const [nodes, edges] = #{config};\n" + File.read(File.join(__dir__, 'network-topology.js'))
chart = {
  id: 1, type: 'volkovlabs-echarts-panel', title: '网络拓扑',
  description: '蓝色表示网络接入，紫色表示 DNS 依赖。流光表示两端主指标正常，红色虚线表示端点异常，灰色虚线表示缺少数据。连线不代表实际流量或端到端探测。点击节点或指标查看详情。',
  gridPos: {x: 0,y: 3,w: 24,h: [12, cards.size * 3 + 1].max},
  datasource: SOURCE, targets: @queries, fieldConfig: {defaults: {}, overrides: []},
  options: {editorMode: 'code', getOption: code}
}

dashboard = JSON.parse(File.read(File.join(__dir__, '../grafana/templates/network-overview.json')))
chart[:gridPos][:y] = 4
dashboard['panels'].drop(4).each do |panel|
  [panel, *panel['panels']].each { |item| item['gridPos']['y'] += chart[:gridPos][:h] }
end
dashboard['panels'].insert(4, chart)
puts JSON.pretty_generate(dashboard)
