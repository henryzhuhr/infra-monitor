// The renderer supplies nodes and edges from the private inventory.
const values = new Map(context.panel.data.series.map(frame =>
  [frame.refId, frame.fields.find(f => f.type === 'number')?.values.at(-1)]));
const motion = !matchMedia('(prefers-reduced-motion: reduce)').matches;
const colors = ['#5794F2', '#56CADA', '#B794FA'];
const green = '#55dbaf', red = '#ff6378', grey = '#8995a5';
const state = node => values.get(node.metrics[0].status);
const groups = colors.map((_, col) => nodes.filter(n => n.col === col));
const chart = context.panel.chart;
chart.off('click');
chart.on('click', p => {
  const node = nodes[p.seriesIndex];
  const metric = node.metrics[p.info ?? 0];
  const range = context.panel.data.timeRange;
  const params = new URLSearchParams(location.search);
  const time = new URLSearchParams();
  for (const key of ['from','to','timezone','orgId']) {
    if (params.has(key)) time.set(key, params.get(key));
    else if (range?.raw?.[key]) time.set(key, String(range.raw[key]));
  }
  window.location.assign(metric.url + '&' + time);
});

function draw(node, api) {
  const w = api.getWidth(), h = api.getHeight(), narrow = w < 640;
  const bw = Math.min(narrow ? 390 : 262, narrow ? w - 48 : w * .266);
  const step = h / nodes.length;
  const children = [];
  function position(n) {
    const group = groups[n.col];
    const x = narrow ? w/2 : w/2 + (n.col-1)*Math.min(w*.35,375);
    const y = narrow ? step*(nodes.indexOf(n)+.5) :
      32 + (h-32)*(.5+(group.indexOf(n)-(group.length-1)/2)/Math.max(3,group.length));
    return [x,y];
  }
  const [x,y] = position(node);
  const left = x-bw/2, right = x+bw/2;
  for (const edge of edges.filter(e => e.from === node.id)) {
    const dest = nodes.find(n => n.id === edge.to);
    const [u,v] = position(dest);
    const dns = edge.type === 'dns';
    const statuses = [state(node), state(dest)];
    const live = statuses.every(s => s === 1);
    const stroke = live ? colors[dns ? 2 : 0] : statuses.includes(0) ? red : grey;
    const side = Math.sign(u-x), a = x+side*bw/2, b = u-side*bw/2;
    const peers = edges.filter(e => e.type === edge.type);
    const gap = 5 + 14*(peers.indexOf(edge)+1)/(peers.length+1);
    const rail = dns ? right+gap : left-gap;
    const bend = a+(b-a)*gap/24;
    const points = narrow ? [[x,y],[rail,y],[rail,v],[u,v]] :
      Math.abs(node.col-dest.col) === 2 ?
        [[a,y],[a+side*18,y],[a+side*18,36],[b-side*18,36],[b-side*18,v],[b,v]] :
        [[a,y],[bend,y],[bend,v],[b,v]];
    const line = {type:'polyline',silent:true,shape:{points}};
    children.push({...line,z2:0,style:{stroke,fill:'none',lineWidth:1.6,lineDash:live?null:[5,5]}});
    if (motion && live) children.push({...line,z2:1,style:{stroke:dns?'#f3deff':'#c0f6ff',
      lineWidth:2.6,fill:'none',lineDash:[10,52],lineDashOffset:0},
      keyframeAnimation:{duration:1450,loop:true,keyframes:[{percent:1,style:{lineDashOffset:-62}}]}});
  }
  function text(value, tx, ty, width, size, fill, align='left', info=0) {
    children.push({type:'text',info,cursor:'pointer',z2:5,style:{text:value,x:tx,y:ty,width,
      overflow:'truncate',align,verticalAlign:'middle',font:'500 '+size+'px sans-serif',fill}});
  }
  if (!narrow && groups[node.col][0] === node)
    text(['网络基础设施','局域网设备','外部 DNS 服务'][node.col],x,16,bw,14,colors[node.col],'center');
  const height = narrow ? Math.min(step-6,98) : Math.min(147,(h-32)/groups[node.col].length-10);
  const top = y-height/2, compact = height < 120;
  const ink = '#e4edf7', accent = colors[node.col];
  const status = state(node), dot = status===1 ? green : status===0 ? red : grey;
  children.push({type:'rect',z2:3,cursor:'pointer',shape:{x:left,y:top,width:bw,height,r:10},
    style:{fill:node.col===2?'#231f32':'#182532',stroke:accent+'88'}});
  const cy = top+(compact?14:22), cx=left+16;
  children.push({type:'circle',z2:4,shape:{cx,cy,r:4},style:{fill:dot}});
  if (motion && status===1) children.push({type:'circle',silent:true,z2:4,shape:{cx,cy,r:5},
    style:{fill:'none',stroke:green},keyframeAnimation:{duration:1900,loop:true,
      keyframes:[{percent:1,shape:{r:11},style:{opacity:0}}]}});
  text(node.name,left+31,cy,bw-54,bw<190?13:15,ink);
  text('↗',right-10,cy,16,14,accent,'right');
  text(node.address,left+31,cy+(compact?17:23),bw-39,12,'#a2b3c6');
  const start = top+(compact?43:64), row = (height-(start-top)-5)/node.metrics.length;
  node.metrics.forEach((m,i)=>{
    const s=values.get(m.status), value=values.get(m.value), my=start+row*(i+.5);
    const reading=s===0?'失败':s===1 && Number.isFinite(value) && value>=0 ? value.toFixed(1)+m.unit:'—';
    children.push({type:'rect',z2:4,info:i,cursor:'pointer',
      shape:{x:left+7,y:my-row/2+1,width:bw-14,height:row-2,r:5},style:{fill:accent+'18'}});
    text('●',left+12,my,12,10,s===1?green:s===0?red:grey,'left',i);
    text(m.caption,left+26,my,bw-103,12,ink,'left',i);
    text(reading,right-12,my,72,13,s===0?red:ink,'right',i);
  });
  return {type:'group',children};
}
return {animation:motion,series:nodes.map((n,i)=>({type:'custom',coordinateSystem:'none',
  data:[i],renderItem:(_,api)=>draw(n,api)}))};
