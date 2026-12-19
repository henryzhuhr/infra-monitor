function val(k){return context.panel.data.series.flatMap(s=>s.fields).find(f=>f.labels?.slot===k&&f.type==='number')?.values.at(-1)}
const on=val('online')===1,c=on?'#58dbaf':'#96a3b3',chart=context.panel.chart
chart.off('click');chart.on('click',()=>window.location.assign(url))
return {series:[{type:'custom',coordinateSystem:'none',data:[0],renderItem:(_,a)=>{
const w=a.getWidth(),h=a.getHeight(),children=[],add=o=>children.push({...o,cursor:'pointer'})
const box=(x,y,width,height,fill,r=5)=>add({type:'rect',shape:{x,y,width,height,r},style:{fill}})
const text=(x,y,text,fill,size,align='left',width=w)=>add({type:'text',style:{x,y,text,fill,font:'600 '+size+'px sans-serif',verticalAlign:'middle',align,width,overflow:'truncate'}})
box(1,1,w-2,h-2,{type:'linear',x:0,y:0,x2:1,y2:1,colorStops:[{offset:0,color:'#1c313d'},{offset:1,color:'#161d28'}]},13)
add({type:'circle',shape:{cx:20,cy:28,r:4},style:{fill:c}})
if(on&&!matchMedia('(prefers-reduced-motion: reduce)').matches)add({type:'circle',shape:{cx:20,cy:28,r:5},style:{stroke:c,fill:'transparent'},keyframeAnimation:{duration:2200,loop:true,keyframes:[{percent:1,shape:{r:11},style:{opacity:0}}]}})
text(36,28,name,'#e2eef8',w<320?13:16,'left',w-115)
text(w-45,28,on?'在线 ↗':mac?'未上报':'异常',c,12,'right')

const keys=Number.isFinite(val('gpu'))?['cpu','ram','gpu']:['cpu','ram']
keys.forEach((k,i)=>{
const y=45+(i+.5)*(h-86)/keys.length,v=val(k),color=['#69aaff','#40cad9','#c289fa'][i]
text(16,y,['CPU','内存','GPU'][i],'#bbcada',13)
box(62,y-3,w-141,6,'#364656')
if(on&&v>0)box(62,y-3,(w-141)*Math.min(1,v/100),6,color)
text(w-15,y,on&&Number.isFinite(v)?v.toFixed(1)+'%':'—',color,14,'right')
})
box(16,h-39,w-32,1,'#324051')
const show=k=>on&&Number.isFinite(val(k))?val(k).toFixed(1)+' °C':'—'
text(16,h-20,tempLabel+'温度  '+show('temp'),'#acc9e8',12)
if(on&&Number.isFinite(val('gt')))text(w-16,h-20,'GPU温度  '+show('gt'),'#d4b3fa',12,'right')
return {type:'group',children}
}}]}
