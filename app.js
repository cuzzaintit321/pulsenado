'use strict';
const MAX_SAMPLES=901;
const SSH_USER_RE=/^[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}$/;
const SSH_HOST_RE=/^[a-zA-Z0-9_](?:[a-zA-Z0-9_.-]{0,251}[a-zA-Z0-9_])?$/;
const $=id=>document.getElementById(id);
const all=q=>Array.from(document.querySelectorAll(q));
const send=msg=>{
  try{
    window.webkit?.messageHandlers?.pulse?.postMessage(JSON.stringify(msg));
  }catch(_err){
    notice('Desktop bridge unavailable');
  }
};
const text=(id,v)=>{const el=$(id);if(el)el.textContent=v;};
function node(tag,content=''){
  const n=document.createElement(tag);
  n.textContent=content;
  return n;
}
function isValidTarget(target){
  if(typeof target!=='string'||!target||target.length>253)return false;
  if(/[\s\x00-\x1f\x7f]/.test(target))return false;
  let hostPart=target;
  const colon=target.lastIndexOf(':');
  if(colon!==-1){
    const portStr=target.slice(colon+1);
    hostPart=target.slice(0,colon);
    if(!/^\d+$/.test(portStr))return false;
    const port=Number(portStr);
    if(!Number.isInteger(port)||port<1||port>65535)return false;
  }
  if(!hostPart||hostPart.includes(':')||hostPart.startsWith('-')||hostPart.startsWith('.')||hostPart.includes('..'))return false;
  let hostname=hostPart;
  if(hostPart.includes('@')){
    const parts=hostPart.split('@');
    if(parts.length!==2)return false;
    const [user,host]=parts;
    if(!SSH_USER_RE.test(user)||user.endsWith('.')||user.endsWith('-')||user.includes('..'))return false;
    hostname=host;
  }
  return SSH_HOST_RE.test(hostname)&&!hostname.includes('..');
}
function withAlpha(color,alpha){
  if(typeof color==='string'){
    const hex=color.trim();
    if(/^#[0-9a-fA-F]{6}$/.test(hex)){
      const r=parseInt(hex.slice(1,3),16), g=parseInt(hex.slice(3,5),16), b=parseInt(hex.slice(5,7),16);
      return `rgba(${r},${g},${b},${alpha})`;
    }
    if(/^#[0-9a-fA-F]{3}$/.test(hex)){
      const r=parseInt(hex[1]+hex[1],16), g=parseInt(hex[2]+hex[2],16), b=parseInt(hex[3]+hex[3],16);
      return `rgba(${r},${g},${b},${alpha})`;
    }
    const rgb=hex.match(/^rgba?\(\s*(\d+)\s*,\s*(\d+)\s*,\s*(\d+)/i);
    if(rgb)return `rgba(${rgb[1]},${rgb[2]},${rgb[3]},${alpha})`;
  }
  return `rgba(99,229,188,${alpha})`;
}
function bytes(v){
  let n=Number.isFinite(v)&&v>=0?v:0, i=0;
  while(n>=1024&&i<5){i++;n/=1024;}
  return n.toFixed(i?1:0)+' '+['B','KiB','MiB','GiB','TiB','PiB'][i];
}
const pct=v=>(Number.isFinite(v)?v:0).toFixed(1)+'%';
let samples=[], pausedHistory=null, latest=null, frozen=null, page=0, remote='', sort=3, dir=-1, selected=null;
const charts=all('article > canvas');
function chart(c,series,limit=100,mini=false){
  if(!c)return;
  const ratio=devicePixelRatio||1, w=c.clientWidth, h=c.clientHeight;
  if(!w||!h)return;
  const history=frozen?pausedHistory:samples;
  if(!history||!history.length)return;
  const span=Number($('period').value)*1000||60000;
  const last=history.at(-1).time;
  const points=history.filter(s=>s.time>=last-span);
  if(!points.length)return;
  c.width=w*ratio;c.height=h*ratio;
  const ctx=c.getContext('2d');
  if(!ctx)return;
  ctx.scale(ratio,ratio);
  const color=getComputedStyle(c).getPropertyValue('--ink').trim()||'#63e5bc';
  if(!mini){
    ctx.strokeStyle='#303643';ctx.lineWidth=1;
    for(let y=1;y<=4;y++){
      ctx.fillStyle='#303643';
      ctx.fillRect(0,Math.floor((h-1)*y/4),w,1);
    }
  }
  const scale=limit>0?limit:Math.max(1,points.reduce((v,p)=>Math.max(v,...series.map(f=>Math.max(0,Number(f(p))||0))),1)*1.12);
  series.forEach((f,i)=>{
    const ink=i?'#e0e5f0':color;
    const coords=points.map(p=>{
      const norm=Math.max(0,Math.min(1,(Number(f(p))||0)/scale));
      return [w*(1-(last-p.time)/span),h-2-(h-4)*norm];
    });
    ctx.beginPath();ctx.moveTo(...coords[0]);
    for(let j=1;j<coords.length;j++){
      const [x,y]=coords[j], [a,b]=coords[j-1];
      ctx.bezierCurveTo((x+a)/2,b,(x+a)/2,y,x,y);
    }
    ctx.strokeStyle=ink;ctx.lineWidth=mini?1.4:2;ctx.stroke();
    if(!i){
      ctx.lineTo(w,h);ctx.lineTo(coords[0][0],h);ctx.closePath();
      const g=ctx.createLinearGradient(0,0,0,h);
      g.addColorStop(0,withAlpha(ink,0.33));g.addColorStop(1,withAlpha(ink,0.02));
      ctx.fillStyle=g;ctx.fill();
    }
    ctx.beginPath();ctx.arc(w-2,coords.at(-1)[1],mini?1.5:3,0,2*Math.PI);
    ctx.fillStyle=ink;ctx.fill();
  });
}
function meter(parent,title,value,n){
  const clamped=Math.max(0,Math.min(100,Number.isFinite(n)?n:0));
  const box=node('div'), row=node('small'), bar=node('progress');
  row.className='row';row.append(node('span',title),node('span',value));
  bar.className='meter';bar.max=100;bar.value=clamped;
  bar.setAttribute?.('aria-label',`${title}: ${pct(clamped)}`);
  box.append(row,bar);parent.append(box);
}
function big(id,v,sub){
  text(id,v);$(id).append(node('small',sub));
}
function overview(d){
  const cores=Array.isArray(d.cores)?d.cores:[];
  const temps=Array.isArray(d.temps)?d.temps:[];
  big('cpu',pct(d.cpu),'utilization');
  const temp=temps.find(t=>/coretemp|k10temp|cpu/i.test(String(t[0]||'')));
  text('cpuinfo',cores.length+' threads'+(temp&&Number.isFinite(temp[2])?'  ·  '+temp[2]+' °C':''));
  big('ram',bytes(d.ram[0]),pct(d.ram[2])+' used');
  text('total',bytes(d.ram[1])+' total');
  $('mem').replaceChildren();
  meter($('mem'),'Physical memory',bytes(d.ram[1]-d.ram[0])+' available',d.ram[2]);
  meter($('mem'),'Swap',d.swap[1]?bytes(d.swap[0])+' / '+bytes(d.swap[1]):'Off',d.swap[2]);
  $('mem').append(node('small','Cached   '+bytes(d.cache)));
  for(const i of [0,2]){
    big(i?'disk':'net','↓ '+bytes(d.speed[i])+'/s','↑ '+bytes(d.speed[i+1])+'/s');
    text(i?'io':'traffic',bytes(d.totals[i])+(i?' read   ·   ':' received   ·   ')+bytes(d.totals[i+1])+(i?' written':' sent'));
  }
  chart(charts[0],[s=>s.cpu]);chart(charts[1],[s=>s.ram]);
  for(const i of [0,2])chart(charts[2+i/2],[s=>s.speed[i],s=>s.speed[i+1]],0);
  const grid=$('cores');
  if(grid.childElementCount!==cores.length){
    grid.replaceChildren();
    cores.forEach((_,i)=>{
      const box=node('div'), title=node('small','CPU '+(i+1));
      title.append(node('span'));
      const c=node('canvas');
      c.setAttribute?.('aria-label','CPU '+(i+1)+' history');
      box.append(title,c);grid.append(box);
    });
  }
  cores.forEach((v,i)=>{
    const box=grid.children[i];
    box.querySelector('span').textContent=Math.round(Number.isFinite(v)?v:0)+'%';
    chart(box.lastChild,[s=>s.cores[i]||0],100,true);
  });
}
function processes(d){
  const query=$('search').value.toLowerCase();
  const list=Array.isArray(d.procs)?d.procs:[];
  const rows=list.filter(r=>r.slice(0,3).join(' ').toLowerCase().includes(query));
  rows.sort((a,b)=>dir*(typeof a[sort]==='string'?a[sort].localeCompare(String(b[sort])):a[sort]-b[sort]));
  text('count',rows.length+' processes');
  const fragment=document.createDocumentFragment();
  for(const r of rows){
    const tr=node('tr');
    for(const val of [String(r[1]),String(r[0]),String(r[2]),pct(r[3]),bytes(r[4])]){
      const cell=node('td',val);cell.title=val;tr.append(cell);
    }
    const cell=node('td');
    if(!remote&&r[5]&&r[0]>1){
      const btn=node('button','End…');
      btn.type='button';
      btn.setAttribute?.('aria-label',`End ${r[1]} (PID ${r[0]})`);
      btn.onclick=()=>{
        selected=r;
        text('question','End '+r[1]+' (PID '+r[0]+')?');
        $('confirm').showModal();
      };
      cell.append(btn);
    }
    tr.append(cell);fragment.append(tr);
  }
  document.querySelector('tbody').replaceChildren(fragment);
}
function render(){
  const d=frozen||latest;if(!d)return;
  text('host',d.host);
  const up=Math.max(0,Number.isFinite(d.uptime)?d.uptime:0);
  text('os',d.os+'   ·   Up '+Math.floor(up/86400)+'d '+Math.floor(up/3600)%24+'h '+Math.floor(up/60)%60+'m');
  text('model',d.model+'   ·   Linux '+d.kernel);
  if(!page)return overview(d);
  if(page===1)return processes(d);
  const grid=$(page===2?'drives':'temps');grid.replaceChildren();
  if(page===2){
    for(const [path,dev,fs,used,total,n,free] of d.drives||[]){
      const card=node('article');card.append(node('b',path),node('p',dev+'  '+fs));
      meter(card,bytes(used)+' of '+bytes(total),pct(n),n);
      card.append(node('small',bytes(free)+' free'));grid.append(card);
    }
  }else{
    for(const [chip,name,t] of d.temps||[]){
      const card=node('article');card.append(node('b',name+'  ·  '+chip));
      const value=node('div',(Number.isFinite(t)?t:0).toFixed(1)+' °C');value.className='big';card.append(value);grid.append(card);
    }
  }
  if(!grid.childElementCount)grid.append(node('p',page===2?'No mounted disks reported.':'No temperature sensors reported by Linux.'));
}
function update(d){
  if(!d||typeof d!=='object')return;
  const first=!latest; latest=d;
  samples.push({time:Date.now(),cpu:d.cpu,ram:d.ram[2],cores:d.cores,speed:d.speed});
  if(samples.length>MAX_SAMPLES)samples.shift();
  if(!frozen){
    text('live','Live');
    if(first){
      show(page);
      send({action:'ready'});
    }else render();
  }
}
function notice(msg){
  const el=$('notice');
  if(el){el.hidden=false;text('notice',String(msg));}
  if(msg!=='Signal sent'&&(remote||!latest))text('live','Offline');
}
function showTargetError(msg){
  const err=$('target-error');
  if(!err)return;
  err.hidden=!msg;
  err.textContent=msg||'';
}
function connect(host){
  const target=typeof host==='string'?host:'';
  if(target&&!isValidTarget(target)){
    const msg='Enter a valid SSH alias, user@host, or user@host:port without spaces or leading "-".';
    if($('switcher')?.open)showTargetError(msg);
    else notice(msg);
    return;
  }
  showTargetError('');
  $('switcher').close();$('notice').hidden=true;
  remote=target;latest=frozen=pausedHistory=selected=null;samples=[];
  text('pause','Ⅱ　Pause');$('pause').setAttribute?.('aria-pressed','false');
  text('hosts',(target||'Local')+' ▾');
  text('live','Waiting');text('host','Connecting…');text('os','');text('model','');
  all('section').forEach(s=>s.hidden=true);
  send({action:'connect',host:target});
}
const tabs=all('nav button');
function show(i){
  page=i;
  tabs.forEach((b,j)=>{
    b.classList.toggle('on',i===j);
    b.setAttribute?.('aria-pressed',String(i===j));
  });
  all('section').forEach((s,j)=>s.hidden=i!==j||!latest);
  render();
}
tabs.forEach((b,i)=>b.onclick=()=>show(i));
$('pause').onclick=()=>{
  if(!latest)return;
  frozen=frozen?null:latest;
  pausedHistory=frozen?samples.slice(-MAX_SAMPLES):null;
  text('pause',frozen?'▶　Resume':'Ⅱ　Pause');
  $('pause').setAttribute?.('aria-pressed',String(Boolean(frozen)));
  text('live',frozen?'Paused':'Live');
  render();
};
$('search').oninput=render;
$('period').onchange=render;
const headers=all('th').slice(0,5);
headers.forEach((th,i)=>{
  const key=[1,0,2,3,4][i];th.tabIndex=0;
  th.onclick=()=>{
    dir=sort===key?-dir:(i<3?1:-1);sort=key;
    headers.forEach((h,idx)=>h.setAttribute?.('aria-sort',idx===i?(dir>0?'ascending':'descending'):'none'));
    render();
  };
  th.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault?.();th.click();}};
});
$('hosts').onclick=()=>{showTargetError('');$('switcher').showModal();};
$('cancel').onclick=()=>{showTargetError('');$('switcher').close();};
$('local').onclick=()=>connect('');
$('connect').onclick=()=>{
  const raw=$('target').value.trim();
  if(!raw){
    showTargetError('Enter a host alias or click "This computer" for local monitoring.');
    return;
  }
  connect(raw);
};
$('target').onkeydown=e=>{if(e.key==='Enter')$('connect').click();};
$('back').onclick=()=>{selected=null;$('confirm').close();};
for(const id of ['end','force'])$(id).onclick=()=>{
  $('confirm').close();
  if(!selected)return;
  const target=selected;
  selected=null;
  send({action:'end',pid:target[0],created:target[5],force:id==='force'});
};
let accent=0;
$('colors').onclick=()=>{
  document.documentElement.setAttribute?.('data-accent',String(++accent%4));
  render();
};
window.onresize=render;
connect('');
