(() => {
  const el = id => document.getElementById(id);
  const text = (id, value) => { el(id).textContent = value; };
  const format = new Intl.NumberFormat('ru-RU', {maximumFractionDigits: 1});
  const time = new Intl.DateTimeFormat('ru-RU', {timeZone:'Europe/Moscow',hour:'2-digit',minute:'2-digit'});
  const stamp = new Intl.DateTimeFormat('ru-RU', {timeZone:'Europe/Moscow',day:'2-digit',month:'2-digit',hour:'2-digit',minute:'2-digit',second:'2-digit'});
  const day = new Intl.DateTimeFormat('ru-RU',{timeZone:'Europe/Moscow',day:'2-digit',month:'2-digit'});
  const val = (v, unit='') => Number.isFinite(v) ? format.format(v) + unit : '—';
  const gib = v => val(v / 1073741824);
  const labels = ['','CPU','Температура','Память'];
  const units = ['',' %',' °C',' %'];
  const colors = ['','#8ce4b1','#f5bd83','#80c7e8'];
  let period = '1h', data = null, metric = 1, selected = null, plot = null, requestId = 0;
  let lastGraphFetch = 0;
  async function get(url) {
    const response = await fetch(url,{cache:'no-store'});
    if (!response.ok || !response.headers.get('content-type')?.includes('application/json')) throw Error('unavailable');
    return response.json();
  }
  function update(sample) {
    if(!sample || Date.now()/1000-sample.ts>20) throw Error('stale');
    text('v-cpu',val(sample.cpu,' %'));text('v-temp',val(sample.temp,' °C'));
    text('v-ram',val(sample.ram,' %'));text('v-disk',val(100*sample.disk_used/sample.disk_total,' %'));
    text('s-cpu',sample.cores+' ядра · '+val(sample.mhz/1000,' ГГц'));
    text('s-temp',sample.temp==null?'Нет данных датчика':'Датчик процессора');
    text('s-ram',gib(sample.memory_used)+' из '+gib(sample.memory_total)+' ГиБ');
    text('s-disk',gib(sample.disk_used)+' из '+gib(sample.disk_total)+' ГиБ');
    const mins=Math.floor(sample.uptime/60), days=Math.floor(mins/1440);
    text('uptime',(days ? days+' д ' : '') + Math.floor(mins%1440/60)+' ч '+(mins%60)+' мин');
    text('wan',sample.wan?'PPPoE подключён':'Нет соединения PPPoE');
    text('fresh','Обновлено '+stamp.format(sample.ts*1000).split(', ').pop()+' МСК');
    el('fresh').dataset.live='yes';
  }
  const holder=el('chart'), canvas=holder.querySelector('canvas'), ctx=canvas.getContext('2d');
  function draw() {
    const width=holder.clientWidth, height=holder.clientHeight, dpr=Math.min(window.devicePixelRatio||1,3);
    if(!width || !height || !ctx) return;
    canvas.width=Math.round(width*dpr); canvas.height=Math.round(height*dpr); ctx.scale(dpr,dpr);
    const left=34,right=width-12,top=14,bottom=height-26;
    const pts=data?.points||[], first=pts[0]?.[0];
    plot=null;
    ctx.font='12px system-ui';ctx.fillStyle='#a5b5b2';ctx.textBaseline='middle';ctx.textAlign='right';
    const readings=pts.map(p=>p[metric]).filter(Number.isFinite);
    const ymax=metric===2 ? Math.max(60,Math.ceil(Math.max(0,...readings)/20)*20) : 100;
    const toY=v=>bottom-(bottom-top)*v/ymax;
    for(let i=0;i<=4;i++){
      const y=toY(i*ymax/4);ctx.fillText(String(i*ymax/4),left-7,y);
      ctx.beginPath();ctx.strokeStyle='#29353a';ctx.lineWidth=1;ctx.moveTo(left,y);ctx.lineTo(right,y);ctx.stroke();
    }
    if(!pts.length || !readings.length){
      ctx.textAlign='center';ctx.fillText(data?'Пока нет измерений':'Загрузка…',(left+right)/2,(top+bottom)/2);
      text('chart-value',data?'Ожидание измерений':'Загрузка истории…');text('chart-step','');return;
    }
    const start=Math.max(data.from,first), end=Math.max(data.to,start+1);
    const toX=t=>left+(right-left)*(t-start)/(end-start);
    plot={start,end,left,right};
    const tickCount=width<410 ? 3:5;
    for(let i=0;i<tickCount;i++){
      const t=start+(end-start)*i/(tickCount-1);
      const formatter=end-start>86400?day : end-start<120?null:time;
      const label=formatter?formatter.format(t*1000):stamp.format(t*1000).split(', ').pop();
      ctx.fillStyle='#a5b5b2';ctx.textAlign=i===0?'left':i===tickCount-1?'right':'center';
      ctx.fillText(label,toX(t),height-9);
    }
    const segments=[];let segment=[];
    for(const p of pts){
      const last=segment[segment.length-1];
      if(!Number.isFinite(p[metric]) || (last && p[0]-last[0]>data.step*1.8)){
        if(segment.length) segments.push(segment);segment=[];
      }
      if(Number.isFinite(p[metric])) segment.push(p);
    }
    if(segment.length) segments.push(segment);
    const color=colors[metric];
    for(const line of segments){
      const path=new Path2D();
      line.forEach((p,i)=>path[i?'lineTo':'moveTo'](toX(p[0]),toY(p[metric])));
      const fill=new Path2D(path);fill.lineTo(toX(line.at(-1)[0]),bottom);fill.lineTo(toX(line[0][0]),bottom);fill.closePath();
      const gradient=ctx.createLinearGradient(0,top,0,bottom);gradient.addColorStop(0,color+'46');gradient.addColorStop(1,color+'0a');
      ctx.fillStyle=gradient;ctx.fill(fill);ctx.strokeStyle=color;ctx.lineWidth=2;ctx.stroke(path);
      if(line.length===1){ctx.beginPath();ctx.arc(toX(line[0][0]),toY(line[0][metric]),2.5,0,2*Math.PI);ctx.fillStyle=color;ctx.fill();}
    }
    let idx=pts.length-1;
    if(selected!=null) idx=pts.reduce((best,p,i)=>Math.abs(p[0]-selected)<Math.abs(pts[best][0]-selected)?i:best,0);
    const p=pts[idx], x=toX(p[0]);
    if(selected!=null){ctx.beginPath();ctx.strokeStyle='#9fb3a9';ctx.setLineDash([3,4]);ctx.moveTo(x,top);ctx.lineTo(x,bottom);ctx.stroke();ctx.setLineDash([]);}
    if(Number.isFinite(p[metric])){ctx.beginPath();ctx.arc(x,toY(p[metric]),3.5,0,2*Math.PI);ctx.fillStyle=color;ctx.fill();}
    text('chart-value',stamp.format(p[0]*1000)+' · '+labels[metric]+' '+val(p[metric],units[metric]));
    text('chart-step','Среднее за '+(data.step<60?data.step+' с':data.step/60+' мин'));
  }
  function pick(event){
    if(!plot) return;
    const x=event.clientX-holder.getBoundingClientRect().left;
    selected=plot.start+(plot.end-plot.start)*Math.min(1,Math.max(0,(x-plot.left)/(plot.right-plot.left)));draw();
  }
  holder.addEventListener('pointermove',pick);holder.addEventListener('pointerdown',pick);
  holder.addEventListener('pointerleave',event=>{if(event.pointerType==='mouse'){selected=null;draw();}});
  holder.addEventListener('keydown',event=>{
    if(!['ArrowLeft','ArrowRight'].includes(event.key)||!data?.points.length)return;
    event.preventDefault();const pts=data.points;
    const idx=selected==null?pts.length-1:pts.reduce((b,p,i)=>Math.abs(p[0]-selected)<Math.abs(pts[b][0]-selected)?i:b,0);
    selected=pts[Math.min(pts.length-1,Math.max(0,idx+(event.key==='ArrowLeft'?-1:1)))][0];draw();
  });
  async function history(){
    const id=++requestId;lastGraphFetch=Date.now();
    try{const result=await get('/api/device/history?period='+period);if(id===requestId){data=result;draw();}}
    catch{if(id===requestId)text('chart-value','История временно недоступна');}
  }
  document.querySelectorAll('[data-period]').forEach(button=>button.onclick=()=>{
    period=button.dataset.period;selected=null;data=null;
    document.querySelectorAll('[data-period]').forEach(b=>b.setAttribute('aria-pressed',String(b===button)));draw();history();
  });
  el('metric').onchange=()=>{metric=Number(el('metric').value);selected=null;draw();};
  new ResizeObserver(draw).observe(holder);
  async function poll(){
    if(!document.hidden){
      try{update(await get('/api/device'));}catch{text('fresh','Показания не обновляются');el('fresh').dataset.live='no';}
      if(Date.now()-lastGraphFetch>=(period==='1h'?15000:60000))history();
    }
    setTimeout(poll,5000);
  }
  history();poll();
})();
