(k)=>{
const Q=s=>document.querySelector(s), I={out:'M12 5v14M6 13l6 6 6-6',plan:'M4 5h16v15H4zM4 10h16M8 3v4M16 3v4',people:'M9 11a3 3 0 1 0 0-6 3 3 0 0 0 0 6zM3 20c0-3 2.5-5 6-5s6 2 6 5M17 5a3 3 0 0 1 0 6M18 15c2 .4 3 2 3 5',money:'M3 7a2 2 0 0 1 2-2h14a2 2 0 0 1 2 2v11a2 2 0 0 1-2 2H5a2 2 0 0 1-2-2zM3 9h18M16 14h3',save:'M4 12a8 8 0 1 0 2.5-5.8L4 8M4 3v5h5M12 8v4l3 2',up:'m3 17 6-6 4 4 8-9M15 6h6v6',bars:'M6 20v-8M12 20V4M18 20v-5',list:'M8 6h12M8 12h12M8 18h12M4 6h.01M4 12h.01M4 18h.01',bill:'M6 2h12v20l-3-2-3 2-3-2-3 2zM9 8h6M9 13h6',tag:'M3 3h8l10 10-8 8L3 11zM7.5 7.5h.01'};
const ic=(n,c='')=>`<svg class="rv-ic ${c}" viewBox="0 0 24 24"><path d="${I[n]||n}"/></svg>`, chev=ic('m9 5 7 7-7 7','rv-chev');
const icon=(n,kd)=>n.startsWith('<')?n:`<span class="rv-i rv-${kd}"><svg viewBox="0 0 24 24"><path d="${I[n]||n}"/></svg></span>`;
const row=(n,note,v,o={})=>`<a class="rv-row${o.bar!=null?' has-bar':''}${o.last?' is-last':''}"${o.bar!=null?` style="--w:${o.bar}%"`:''}>${o.icon?icon(o.icon,o.k||'p'):''}<span class="rv-t"><b><bdi>${n}</bdi></b>${note?`<small>${note}</small>`:''}</span>${o.btn?`<span class="rv-btn is-small is-main">${o.btn}</span>`:`<span class="rv-v${o.tone?' is-'+o.tone:''}"><bdi class="fig">${v}</bdi></span>`}</a>`;
const other=(t,v)=>`<a class="rv-other"><span>${t}</span>${v?`<span class="rv-v"><bdi class="fig">${v}</bdi></span>`:''}<i class="rv-go">${chev}</i></a>`;
const art='<svg class="rv-art" viewBox="0 0 390 130" preserveAspectRatio="none"><path d="M0 62C60 34 128 80 206 54S326 4 390 24V130H0z"/><path d="M0 92C76 66 150 104 236 80S340 42 390 56V130H0z"/></svg>';
const sheet=(t,kd,n,fig,note,b)=>`<section class="rv-s rv-${kd} rv-${n}">${art}<header class="rv-h"><div class="rv-h-text"><h2>${t}</h2>${note?`<small>${note}</small>`:''}</div>${fig?`<span class="rv-fig"><bdi class="fig">${fig}</bdi></span>`:''}</header>${b}</section>`;
const hero=(t,u,em)=>`<p class="rv-hero" style="--em:${em||t.length*.6};--unit:${u?u.length+1:0}"><b><bdi class="fig">${t}</bdi></b>${u?`<small>${u}</small>`:''}</p>`;
const pill=(t,m)=>`<a class="rv-pill${m?' is-main':''}"><span>${t}</span></a>`;
const page=(label,body,sheets)=>`<header class="rv-head is-plain"><div class="rv-deep"><div class="rv-top"><p class="rv-label">${label}</p></div></div><div class="rv-fall">${body}</div></header><div class="rv-stack">${sheets}</div>`;
const rowIcon=n=>{for(const r of document.querySelectorAll('.rv-row')){if(r.querySelector('b')?.innerText.trim()===n)return r.querySelector('.rv-i').outerHTML}return null};
const sky=s=>{document.body.className=document.body.className.replace(/rv-inner/,'rv-page').replace(/rv-sky-\w+/,'rv-sky-'+s);};
const title=t=>{const e=Q('.phone-appbar-title')||Q('.phone-header h1');document.querySelectorAll('.phone-appbar-title').forEach(x=>x.textContent=t);const h=Q('main h1');if(h)h.textContent=t};
const M=Q('main');
if(k.startsWith('afford')){
  const st=k.split('-')[1], amt={ask:'',yes:'6,000',plan:'100,000',no:'140,000'}[st];
  const field=`<label style="display:block"><input value="${amt}" placeholder="0" inputmode="decimal" style="width:100%;height:64px;box-sizing:border-box;border:0;border-radius:20px;padding:0 20px;background:var(--rv-track);color:var(--rv-ink);font:800 28px/1 var(--display,inherit)" aria-label="How much is it?"></label><div class="rv-btns" style="margin-top:12px;display:flex;gap:8px"><a class="rv-btn is-small">Today</a><a class="rv-btn is-small">Any account</a></div>`;
  const calc=(l,r)=>r.map(([a,b,t])=>`<div class="rv-row"><span class="rv-t"><b>${a}</b></span><span class="rv-v${t?' is-'+t:''}"><bdi class="fig">${b}</bdi></span></div>`).join('');
  const ask=sheet('How much is it?','b',1,'','',field);
  const more=sheet('More about it','n',3,'','',other('Plan this purchase')+other('What if I get paid late?')+other('What if a bill changes?'));
  if(st==='ask') M.innerHTML=page('Safe to spend',hero('82,455','EGP',3.26),ask);
  else M.innerHTML=page('Can I afford it?',{yes:hero('Yes','',2)+'<p class="rv-say">you keep 76,455 safe to spend</p>',plan:hero('Not quite','',5)+'<p class="rv-say">it takes 17,545 from your plan</p>',no:hero('No','',1.6)+'<p class="rv-say">you are 18,799 short</p>'}[st],ask+sheet('How it adds up','g',2,'','',calc('',{yes:[['Safe to spend','82,455'],['This purchase','−6,000'],['You keep','76,455','good'],['Lowest point ahead, 1 Nov','66,333']],plan:[['Safe to spend','82,455'],['This purchase','−100,000'],['From your budget and savings','17,545','bad']],no:[['Free cash','121,201'],['This purchase','−140,000'],['Short by','18,799','bad']]}[st]))+more);
}
if(k==='stocks'){
  const s=[...document.querySelectorAll('.rv-s')].find(x=>x.querySelector('h2')?.innerText.trim()==='Stocks');s.querySelector('header').remove();s.classList.replace('rv-3','rv-1');
  const add=Q('.rv-pills').outerHTML;
  M.innerHTML=page('Stocks',hero('29,730','EGP',3.26)+'<p class="rv-say">+3,420 gained, 8% of what you invest</p>'+add,s.outerHTML+sheet('More about it','n',3,'','',other('Everything you hold','352,486')));
}
if(k==='food'){
  const bars=[['Apr',5625],['May',5459],['Jun',4717],['Jul',5504],['Aug',5504],['Sep',5044]],W=342,H=150,mx=5900,u=5331,y=v=>H-24-(v/mx)*(H-44);
  const svg=`<svg viewBox="0 0 ${W} ${H}" style="width:100%;display:block;margin:4px 0 10px" role="img">${bars.map(([m,v],i)=>{const x=i*57+7;return `<rect x="${x}" y="${y(v)}" width="42" height="${H-24-y(v)}" rx="7" fill="${i===5?'#C0336B':'#EFA9C2'}"/><text x="${x+21}" y="${y(v)-6}" text-anchor="middle" font-size="12" font-weight="700" fill="#0D2233">${(v/1000).toFixed(1)}k</text><text x="${x+21}" y="${H-6}" text-anchor="middle" font-size="12.5" fill="#304A5C">${m}</text>`}).join('')}</svg>`;
  const phone=document.documentElement.classList.contains('phone');
  if(phone){const s=Q('.phone-section');const n=s.cloneNode(false);n.innerHTML=`<header class="phone-section-head"><span class="phone-head-text"><h2>Six months</h2><small>5,331 in a usual month</small></span><a class="phone-quiet">The year${s.querySelector('.phone-quiet svg').outerHTML}</a></header>${svg}`;s.after(n);
  }else{const a=Q('.category-sheet-actions');const d=document.createElement('div');d.innerHTML=`<h3 class="category-sheet-sub">Six months</h3><p class="muted small">5,331 in a usual month</p><div style="max-width:420px">${svg}</div>`;a.before(d);const b=document.createElement('a');b.className='btn';b.textContent='The year';a.append(b)}
}
if(k==='payday'){
  const s=[...document.querySelectorAll('.rv-s')].find(x=>x.querySelector('h2')?.innerText.trim()==='Waiting for you');const r=s.querySelector('.rv-row');
  r.insertAdjacentHTML('beforebegin',row('Salary arrived','133,201 to share out','',{icon:'money',k:'g',btn:'Share it out'}));
  const rs=[...s.querySelectorAll('.rv-row')];rs[1].querySelector('.rv-btn').classList.remove('is-main');rs[3].remove();s.querySelector('.fig').textContent='14';s.querySelector('.rv-other span').textContent='11 more can wait';
  document.querySelectorAll('.rv-hello span').forEach(e=>e.textContent='Payday is today');
}
if(k==='every'){
  const D=[['Housing & rent',12000,12000],['Loan payments',7500,4500],['Food & groceries',5044,5504],['Health',2700,900],['Gifts & donations',2200,2200],['Eating out',1752,2043],['Utilities & bills',1720,1960],['Zakat',1000,0],['Transportation',798,785],['Entertainment',339,14539],['Other personal',150,150],['Fees & charges',65,40]];
  const f=n=>n.toLocaleString('en-US');
  M.innerHTML=page('Spent, September',hero('35,268','EGP',3.26)+'<p class="rv-say">12 categories</p>',sheet('Every category','p',1,'','against August',D.map(([n,v,b],i)=>{const d=v-b;return row(n,d?(d>0?'+':'−')+f(Math.abs(d)):'the same',f(v),{bar:v/120,icon:window.CATI?.[n]||'tag',last:i===11})}).join('')));
}
if(k==='who'){
  const s=[...document.querySelectorAll('.rv-s')].find(x=>x.querySelector('h2')?.innerText.trim()==='Who got it');s.querySelectorAll('.rv-row').forEach(r=>{r.classList.remove('is-last');const c=document.createElement('i');});
  s.insertAdjacentHTML('beforeend',other('22 more names','15,333'));
}
if(k.startsWith('home-')){
  const o=k.split('-')[1],p=Q('.rv-pills'),fall=p.parentElement;
  const S='font-family:var(--body);color:var(--rv-ink)';
  if(o==='a') p.outerHTML=`<div class="rv-pills" style="flex-wrap:nowrap;margin-top:18px;margin-bottom:14px"><a class="rv-pill is-main" style="padding-inline:18px 13px;min-height:48px;border-radius:24px"><span>82,455 safe to spend</span>${chev}</a><a class="rv-pill" style="min-height:48px;border-radius:24px;padding-inline:14px"><span>Afford it?</span></a></div>`;
  if(o==='b') p.outerHTML=`<p class="rv-say" style="margin-top:8px;font-size:17px;display:flex;align-items:center;gap:5px"><b style="font-weight:800">82,455</b> safe to spend ${chev}</p><div class="rv-pills" style="margin-top:16px;margin-bottom:14px"><a class="rv-pill is-main" style="min-height:48px;border-radius:24px;padding-inline:20px 14px"><span>Can I afford it?</span>${chev}</a></div>`;
  if(o==='c') p.outerHTML=`<div style="display:flex;align-items:center;gap:12px;max-width:420px;box-sizing:border-box;margin:18px 0 14px;padding:12px 12px 12px 20px;border-radius:26px;background:var(--rv-glass);${S}"><a style="flex:1;color:inherit;text-decoration:none"><small style="display:block;font:600 13px/1.3 var(--body);color:var(--rv-ink2)">Safe to spend</small><b style="font:800 24px/1.15 var(--display);display:inline-flex;align-items:center;gap:4px">82,455 ${chev}</b></a><a class="rv-pill is-main" style="min-height:48px;border-radius:24px;padding-inline:18px"><span>Can I afford it?</span></a></div>`;
}
if(k.startsWith('sheet-')){
  const st=k.split('-')[1],A={ask:['','',''],yes:['6,000','Yes','you keep 76,455 safe to spend'],plan:['100,000','Not quite','it takes 17,545 from your plan'],no:['140,000','No','you are 18,799 short']}[st];
  const C={yes:'var(--rv-good)',plan:'#8A5300',no:'var(--rv-bad)'}[st];
  document.querySelectorAll('.phone-tabbar').forEach(e=>e.style.display='none');
  const phone=document.documentElement.classList.contains('phone');
  const chip=t=>`<a class="rv-btn is-small" style="background:var(--rv-well);min-height:44px;padding:0 18px">${t}</a>`;
  const d=document.createElement('div');d.innerHTML=`<div style="position:fixed;inset:0;background:#04122a99;z-index:900"></div><div style="position:fixed;z-index:901;${phone?'left:0;right:0;bottom:0;border-radius:36px 36px 0 0':'left:50%;top:50%;transform:translate(-50%,-50%);width:440px;border-radius:32px'};padding:${phone?'12px':'28px'} 28px 32px;box-sizing:border-box;background:linear-gradient(var(--rv-rec-c),var(--rv-card) 130px) var(--rv-card);color:var(--rv-ink)">${phone?'<span style="display:block;width:36px;height:4px;border-radius:2px;background:#0d223330;margin:0 auto 18px"></span>':''}<h2 style="margin:0 0 16px;font:800 22px/1.2 var(--display);color:inherit">Can I afford it?</h2><div style="display:flex;align-items:baseline;gap:8px;padding:16px 22px;border-radius:24px;background:var(--rv-well);font:800 38px/1.1 var(--display)">${A[0]||'<span style="opacity:.35">0</span>'}<small style="font:600 14px/1 var(--body)">EGP</small></div><div style="display:flex;gap:10px;margin:14px 0 ${A[1]?'22px':'6px'}">${chip('Today')}${chip('Any account')}</div>${A[1]?`<p style="margin:0;font:800 40px/1.1 var(--display);color:${C}">${A[1]}</p><p style="margin:6px 0 0;font:600 16px/1.4 var(--body)">${A[2]}</p><div style="margin-top:14px">${other('How it adds up')}${other('Plan this purchase')}</div>`:''}${phone&&!A[1]?`<div style="margin:18px -28px -32px;padding:10px 8px 26px;background:#CFD5DB;display:grid;grid-template-columns:repeat(3,1fr);gap:7px">${['1','2','3','4','5','6','7','8','9','.','0','⌫'].map(x=>`<span style="height:46px;border-radius:8px;background:#fff;display:grid;place-items:center;font:500 22px/1 var(--body)">${x}</span>`).join('')}</div>`:''}</div>`;
  document.body.append(d);
}
if(k==='food'){const b=Q('.phone-two-actions');if(b&&document.documentElement.classList.contains('phone')){b.style.setProperty('margin-top','14px','important');b.style.setProperty('margin-bottom','28px','important')}}
}
