// Each device has a single instant query with one labelled series per reading.
const frames = context.panel.data.series;
function read(ref, key) {
  for (const frame of frames) {
    if (frame.refId !== ref) continue;
    const field = frame.fields.find(f => f.type === 'number' && (!key || f.labels?.slot === key));
    if (field) return field.values.at(-1);
  }
}
const count = devices.length;
const motion = !matchMedia('(prefers-reduced-motion: reduce)').matches;
const nodes = devices.map(([name, link, mac], i) => {
  const value = key => read('D' + i, key);
  const fmt = (key, unit) => Number.isFinite(value(key)) ? value(key).toFixed(1) + unit : '—';
  const online = value('online') === 1;
  const status = mac ? (online ? '上报正常' : '未上报') : (online ? '抓取正常' : '采集异常');
  const age = value('age');
  const detail = [name, status];
  if (online) detail.push('CPU  ' + fmt('cpu', '%'), '内存  ' + fmt('ram', '%'), '温度  ' + fmt('temp', ' °C'));
  detail.push((mac ? '最近上报  ' : '最近抓取  ') + (Number.isFinite(age) ? Math.max(0, Math.round(age)) + ' 秒前' : '未知'));
  return {name, link, online, detail, status, mac};
});
const hosts = read('H') === 1, macs = read('M') === 1;
const available = read('P') === 1;
nodes.push(
  {name:'OTel Collector', online:hosts && macs, status:hosts && macs ? '双出口正常' : '出口待确认'},
  {name:'Prometheus', online:available, status:available ? '查询可用' : '查询异常'},
  {name:'Grafana', online:true, status:'展示端'}
);
const chart = context.panel.chart;
chart.off('click');
chart.on('click', p => {
  const link = nodes[p.seriesIndex]?.link;
  if (link) window.location.assign(link);
});
function draw(i, api) {
  const w = api.getWidth(), h = api.getHeight(), small = w < 740;
  const rows = Math.ceil(count / 2);
  const bw = Math.min(180, w * (small ? .45 : .21));
  const step = h / (small ? rows + 3 : count);
  function pos(k) {
    if (small) return k < count ? [w * (k % 2 ? .75 : .25), step * (Math.floor(k/2)+.5)] :
      [w/2, step * (rows + k-count+.5)];
    return k < count ? [w*.13, step*(k+.5)] : [w*(.42+.23*(k-count)), h/2];
  }
  const [x,y] = pos(i), n = nodes[i], children = [];
  const color = !n.online ? '#8995a5' : i<count ? '#55dbaf' : '#41d8d3';
  if (i < count+2) {
    const [u,v] = pos(Math.max(count,i+1));
    const live = n.online && (i<count ? (n.mac ? macs : hosts) : available);
    const offset = (i+.5)/count-.5;
    const mid = w*(.5+.055*offset);
    const points = small ? (i<count ? [[x,y],[mid,y],[mid,v]] : [[x,y],[u,v]]) :
      (i<count ? [[x,y],[w*.265,y],[u-bw/2-12,v+offset*44],[u,v+offset*44]] : [[x,y],[u,v]]);
    children.push({type:'polyline',silent:true,z2:0,shape:{points},style:{
      stroke:live?'#348686':'#657384',fill:'none',lineWidth:1.6,lineDash:live?null:[4,5]}});
    if (motion && live) children.push({type:'polyline',silent:true,z2:1,shape:{points},
      style:{stroke:'#abfff3',lineWidth:2,fill:'none',lineDash:[8,48],lineDashOffset:0},
      keyframeAnimation:{duration:1800,loop:true,keyframes:[{percent:1,style:{lineDashOffset:-56}}]}});
  }
  const cursor = n.link?'pointer':'default';
  children.push({type:'rect',cursor,z2:3,shape:{x:x-bw/2,y:y-27,width:bw,height:54,r:10},
    style:{fill:n.online?'#142636':'#232933',stroke:color+'99'}});
  const cx=x-bw/2+13, cy=y-9;
  children.push({type:'circle',cursor,z2:4,shape:{cx,cy,r:4},style:{fill:color}});
  if (motion && n.online) children.push({type:'circle',silent:true,z2:4,shape:{cx,cy,r:5},
    style:{fill:'none',stroke:color},keyframeAnimation:{duration:2200,loop:true,
    keyframes:[{percent:1,shape:{r:11},style:{opacity:0}}]}});
  const short = n.name.replace(' · Apple ', ' · ').replace(/^Linux · /, '')
    .replace(/^Raspberry Pi 4B · .*/, 'Raspberry Pi 4B').replace(/^Jetson · /, '');
  const label = bw<150 ? short.replace('Raspberry Pi', 'Pi').replace(' · ', ' ').replace('OTel Collector','Collector') : short;
  [label,n.status].forEach((text,j)=>children.push({type:'text',cursor,z2:5,style:{
    x:x+(j?0:7),y:y+(j?12:-9),text,width:bw-(j?8:30),overflow:'truncate',
    align:'center',verticalAlign:'middle',font:'600 '+(j?11:bw<125?10:bw<155?11:12)+'px sans-serif',
    fill:j?color:'#e5eef9'}}));
  return {type:'group',children};
}
return {animation:motion,tooltip:{trigger:'item',confine:true,renderMode:'richText',
  formatter:p=>(nodes[p.seriesIndex].detail || []).join('\n')},
  series:nodes.map((n,i)=>({type:'custom',coordinateSystem:'none',data:[i],
    tooltip:{show:i<count},renderItem:(_,api)=>draw(i,api)}))};
