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
CLEAR = 'transparent'
INK = 'inherit'
MUTED = '#8594A8'
BLUE = '#5794F2'
GREEN = '#56C589'
RED = '#F2495C'

def box(name, x, y, w, h, color, links = [], radius = 0)
  {name: name, type: 'rectangle', placement: {left: x, top: y, width: w, height: h, rotation: 0},
   constraint: {horizontal: 'left', vertical: 'top'}, background: {color: {fixed: color}},
   border: {radius: radius, width: 0}, config: {}, links: links}
end

def label(base, text, size, color, align = 'left')
  base.merge(config: {align: align, valign: 'middle', size: size,
                      color: {fixed: color}, text: {mode: 'fixed', fixed: text}})
end

def icon(base, id, color)
  abort '[ERROR] Invalid icon name' unless id.match?(/\A[a-z0-9-]+\z/)
  base.merge(type: 'icon', config: {path: {mode: 'fixed',fixed: "img/icons/unicons/#{id}.svg"},
                                    fill: {fixed: color}})
end

PURPLE = '#B794FA'
CYAN = '#56B8CC'
SOURCE = {type: 'prometheus',uid: 'home-prom'}.freeze
ROUTES = {'dns' => 'dns-detail', 'ping' => 'home-monitor', 'ssh' => 'tcp-detail'}.freeze

def target(key, group, mod, index = 0)
  matches = (key == 'device' ? @hosts : @network).select do |g|
    g['labels'][key] == group && g['labels']['module'] == mod
  end
  targets = matches.flat_map { |g| g.fetch('targets') }
  abort "[ERROR] Invalid target index for #{group}" unless index.is_a?(Integer) && index.between?(0, targets.size - 1)
  targets.fetch(index)
end

def link(title, uid, variable, instance)
  abort '[ERROR] Invalid dashboard UID' unless uid.match?(/\A[\w-]+\z/)
  url = "/d/#{uid}/_?var-#{variable}=#{URI.encode_www_form_component(instance)}&${__url_time_range}"
  [{title: title, url: url, oneClick: true, targetBlank: false}]
end

def start_panel
  @elements, @queries, @overrides = [], [], []
end

def field(key, expr, unit = nil)
  @queries << {refId: "Q#{@queries.length}",expr: "(#{expr}) or vector(-1)",legendFormat: key,instant: true,range: false}
  return unless unit
  @overrides << {matcher: {id: 'byName',options: key},properties: [
    {id: 'unit',value: unit},{id: 'decimals',value: 1},
    {id: 'mappings',value: [{type: 'value',options: {'-1' => {text: '—'}}}]}]}
end

def panel(id, title, x, w, height, description)
  @elements.each do |el|
    pos = el[:placement]
    el[:constraint][:horizontal] = 'center'
    pos[:left] = -pos[:left] - pos[:width]/2.0
  end
  steps = [{value: nil,color: MUTED},{value: 0,color: RED},{value: 1,color: GREEN}]
  {id: id,type: 'canvas',title: title,description: description,
   gridPos: {x: x,y: 3,w: w,h: height},datasource: SOURCE,targets: @queries,
   fieldConfig: {defaults: {color: {mode: 'thresholds'},thresholds: {mode: 'absolute',steps: steps}},overrides: @overrides},
   options: {inlineEditing: false,panZoom: true,zoomToContent: true,showAdvancedTypes: false,
             tooltip: {mode: 'none',disableForOneClick: true},root: {name: 'root',type: 'frame',elements: @elements}}}
end

def metric(key, x, y, width, caption, mod, instance, uid = nil)
  host = mod == 'node'
  if host
    success = %Q(up{job="node",instance=#{instance.to_json}})
    value = %Q(100 * (1 - avg(rate(node_cpu_seconds_total{job="node",instance=#{instance.to_json},mode="idle"}[5m]))))
  else
    sel = %Q({job="network",module=#{mod.to_json},instance=#{instance.to_json}})
    success = "probe_success#{sel}"
    value = "1000 * avg(probe_duration_seconds#{sel} and (#{success} == 1))"
  end
  links = link(caption,uid || ROUTES.fetch(mod),host ? 'host' : 'target',instance)
  field(key,"min(#{success})")
  field("#{key}_value",value,host ? 'percent' : 'ms')
  tint = {'dns'=>'rgba(169,120,255,0.13)','ssh'=>'rgba(60,183,193,0.13)'}.fetch(mod,'rgba(124,150,190,0.09)')
  @elements << box("#{key}_bg",x,y,width,28,tint,links,4)
  dot = box(key,x+8,y+9,10,10,MUTED,links,5)
  dot[:background][:color][:field] = key
  dot[:border] = {width: 1, radius: 5, color: {fixed: 'rgba(100,120,155,0.22)'}}
  @elements << dot
  @elements << label(box("#{key}_caption",x+25,y,width-110,28,CLEAR,links),caption,12,INK)
  @elements << box("#{key}_reading",x+width-87,y,78,28,CLEAR,links).merge(config: {
    text: {mode: 'field',field: "#{key}_value",fixed: ''},color: {fixed: INK},size: 14,align: 'right',valign: 'middle'})
end

ROLES = {
  'router' => [0,'路由器','wifi-router',BLUE],
  'monitoring' => [1,'监控中心','processor',GREEN],
  'workstation' => [1,'工作站','desktop',CYAN],
  'server' => [1,'服务器','server',CYAN],
  'dns' => [2,'公共解析器','globe',PURPLE]
}.freeze
CARD = 224
PITCH = 166

def device(node, key, center, mid)
  role = node.fetch('role')
  _, caption, glyph, accent = ROLES.fetch(role)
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
  links = link(node['name'],uid,host ? 'host' : 'target',instance)
  rows = (dns || node['ssh']) ? 2 : 1
  h = 76 + 34*rows
  x = center-CARD/2
  y = mid-h/2
  bg = dns ? 'rgba(162,110,246,0.065)' : 'rgba(120,150,189,0.065)'
  card = box(key,x,y,CARD,h,bg,links,7)
  card[:border].merge!(width: 1,color: {fixed: dns ? 'rgba(169,129,232,0.35)' : 'rgba(137,160,193,0.38)'})
  @elements << card
  @elements << icon(box("#{key}_icon",x+13,y+19,24,24,CLEAR,links),glyph,accent)
  @elements << label(box("#{key}_name",x+47,y+10,151,23,CLEAR,links),node.fetch('name'),15,INK)
  address = host ? caption : dns ? instance.sub(/:53\z/,'') : instance
  @elements << label(box("#{key}_address",x+47,y+33,164,19,CLEAR,links),address,12,MUTED)
  @elements << icon(box("#{key}_open",x+201,y+11,12,12,CLEAR,links),'arrow-up-right',MUTED)
  main = {'dns'=>'DNS 解析','node'=>'CPU · 5 分钟','ping'=>'ICMP'}[mod]
  metric("#{key}_main",x+11,y+65,202,main,mod,instance,uid)
  if dns
    ping = @network.any? { |g| g['labels']['scope']==node.fetch('ping') && g['labels']['module']=='ping' && g['targets'].include?(address) }
    abort "[ERROR] #{node['name']}: no matching ICMP target" unless ping
    metric("#{key}_ping",x+11,y+99,202,'ICMP','ping',address)
  elsif node['ssh']
    ssh = target('scope',node['ssh'],'ssh',node.fetch('ssh_index',idx))
    abort '[ERROR] SSH address does not match the device address' unless host || ssh.start_with?("#{instance}:")
    metric("#{key}_ssh",x+11,y+99,202,'SSH 握手','ssh',ssh)
  end
  card
end

# Node columns depend on role. Only explicitly configured edges are drawn.
nodes = topology.fetch('nodes')
edges = topology.fetch('edges')
columns = Array.new(3) { [] }
nodes.each do |id,node|
  abort '[ERROR] Node IDs may contain only letters, digits and hyphens' unless id.to_s.match?(/\A[a-zA-Z0-9-]+\z/)
  role = ROLES[node['role']]
  abort "[ERROR] Invalid role for node #{id}" unless role
  columns[role.first] << id
end
start_panel
cards = {}
count = columns.map(&:size).max
abort '[ERROR] Topology cannot be empty' if count.zero?
middle = 48 + (count*PITCH)/2
columns.each_with_index do |ids,col|
  next if ids.empty?
  center = (col-1)*338
  title = ['网络基础设施','局域网设备','外部 DNS 服务'][col]
  color = [BLUE,CYAN,PURPLE][col]
  if col == 2
    group = box('dns-zone',center-128,6,256,count*PITCH+44,'rgba(164,120,240,0.035)',[],10)
    group[:border].merge!(width: 1,color: {fixed:'rgba(170,130,235,0.24)'})
    @elements << group
  end
  @elements << label(box("heading#{col}",center-112,16,CARD,27,CLEAR),title,14,color,'center')
  ids.each_with_index do |id,i|
    mid = middle+(2*i+1-ids.size)*PITCH/2
    cards[id] = device(nodes.fetch(id),"node-#{id}",center,mid)
  end
end
edges.each do |edge|
  from,to,kind = edge.values_at('from','to','type')
  abort "[ERROR] Connection references an unknown node: #{from} / #{to}" unless cards[from] && cards[to]
  dns = kind == 'dns'
  abort '[ERROR] Connection type must be network or dns' unless dns || kind == 'network'
  abort '[ERROR] DNS dependencies must point to a resolver' if dns && nodes[to]['role'] != 'dns'
  a,b = cards[from],cards[to]
  delta = b[:placement][:left]-a[:placement][:left]
  abort '[ERROR] Cannot connect nodes in the same column' if delta.zero?
  side = delta <=> 0
  # Route gateway-to-resolver dependencies above the host cards.
  if delta.abs > 338
    top = 48
    y1 = a[:placement][:top]
    y2 = b[:placement][:top]+b[:placement][:height]/2
    source = {x: 0,y: 1}
    destination = {x: -side,y: 0}
    offset = 1-52.0/(delta.abs-CARD/2)
    vertices = [{x: 0,y: (top-y1).to_f/((y2-y1).nonzero? || 1)},
                {x: offset,y: (top-y1).to_f/((y2-y1).nonzero? || 1)},{x: offset,y: 1}]
  elsif dns
    # Separate cross-row resolver links from direct connections.
    mid = ->(c) { c[:placement][:top] + c[:placement][:height]/2 }
    direction = mid.call(a) <=> mid.call(b)
    source = {x: side,y: direction*0.42}
    destination = {x: -side,y: -direction*0.42}
    vertices = []
  else
    source = {x: side,y: 0}
    destination = {x: -side,y: 0}
    vertices = [{x: 0.5,y: 0},{x: 0.5,y: 1}]
  end
  a[:connections] ||= []
  a[:connections] << {source: source,target: destination,targetName: b[:name],path: 'straight',
    size: {fixed: 1.5,min: 1,max: 4},color: {fixed: dns ? PURPLE : BLUE},
    lineStyle: {style: dns ? 'dashed' : 'solid',animate: false},vertices: vertices}
end
canvas = panel(1,'网络拓扑',0,24,12+[0,count-2].max*5,
  '蓝色实线表示网络接入，紫色虚线表示主机配置的 DNS 解析器，不代表流量路径。单击指标查看详情。绿点为正常，红点为失败，灰点为无数据。')

stats = [
  ['主机采集在线数','sum(up{job="node"})','short',BLUE],
  ['ICMP 成功率 · 5 分钟','100 * avg(instance:probe_success:ratio5m{module="ping"})','percent',GREEN],
  ['DNS 平均解析耗时','1000 * avg(probe_duration_seconds{module="dns"} and (probe_success{module="dns"} == 1))','ms',PURPLE],
  ['SSH 平均握手耗时','1000 * avg(probe_duration_seconds{module="ssh"} and (probe_success{module="ssh"} == 1))','ms',CYAN]
].each_with_index.map do |(title,expr,unit,color),i|
  {id: i+2,type: 'stat',title: title,gridPos: {x: i*6,y: 0,w: 6,h: 3},datasource: SOURCE,
   targets: [{refId: 'A',expr: expr,range: true,instant: false,legendFormat: title}],
   fieldConfig: {defaults: {unit: unit,decimals: unit == 'short' ? 0 : 1,color: {mode: 'fixed',fixedColor: color}},overrides: []},
   options: {textMode: 'value',colorMode: 'value',graphMode: 'area',reduceOptions: {calcs: ['last'],values: false}}}
end
puts JSON.pretty_generate(uid: 'network-topology',title: '网络拓扑',tags: ['infra-topology'],schemaVersion: 39,
  timezone: 'browser',refresh: '30s',time: {from: 'now-6h',to: 'now'},panels: stats + [canvas],
  links: [{type: 'link',title: '网络总览',url: '/d/network-overview/_',keepTime: true}])
