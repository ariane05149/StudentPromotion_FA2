(function(){
"use strict";
const $=(s,r=document)=>r.querySelector(s), $$=(s,r=document)=>Array.from(r.querySelectorAll(s));
const csrf=()=>($('meta[name="csrf-token"]')||{}).content||"";
const esc=s=>String(s==null?"":s).replace(/[&<>"']/g,c=>({"&":"&amp;","<":"&lt;",">":"&gt;",'"':"&quot;","'":"&#39;"}[c]));
function toast(msg,kind){const box=$("#toasts");if(!box)return;const t=document.createElement("div");t.className="toast "+(kind||"info");t.innerHTML="<div style='flex:1'>"+esc(msg)+"</div><button aria-label='Close'>×</button>";box.appendChild(t);t.querySelector("button").onclick=()=>t.remove();setTimeout(()=>t.remove(),kind==="danger"?9000:5000);}
window.toast=toast;
async function postJSON(url,data){const r=await fetch(url,{method:"POST",headers:{"Content-Type":"application/json","X-CSRFToken":csrf()},body:JSON.stringify(data||{})});let j={};try{j=await r.json()}catch(e){j={ok:false,message:"Unexpected response ("+r.status+")"}};j._status=r.status;return j;}

/* flash messages -> toasts */
$$("[data-flash]").forEach(el=>toast(el.dataset.msg,el.dataset.flash));
/* mobile menu */
const mb=$("#menu-btn");if(mb)mb.onclick=()=>$("#sidebar").classList.toggle("open");
/* count-up numbers */
$$("[data-count]").forEach(el=>{const end=+el.dataset.count;let n=0;const step=Math.max(1,Math.ceil(end/30));const iv=setInterval(()=>{n=Math.min(end,n+step);el.textContent=n;if(n>=end)clearInterval(iv)},20)});
/* animated score bars */
setTimeout(()=>$$(".scorebar .fill").forEach(f=>f.style.width=f.dataset.w+"%"),150);

/* ---------- searchable / sortable / paginated tables ---------- */
$$("table[data-table]").forEach(tbl=>{
  const body=tbl.tBodies[0];if(!body)return;let rows=Array.from(body.rows);const size0=+tbl.dataset.page||10;let page=1,size=size0,q="",sortCol=-1,dir=1;
  const wrap=document.createElement("div");wrap.className="table-wrap";tbl.parentNode.insertBefore(wrap,tbl);wrap.appendChild(tbl);
  const tools=document.createElement("div");tools.className="table-tools";
  tools.innerHTML="<input type='search' placeholder='🔎 Search this table…' style='max-width:300px' aria-label='Search table'><span class='small muted count'></span>";
  wrap.parentNode.insertBefore(tools,wrap);
  const pager=document.createElement("div");pager.className="pager";wrap.parentNode.insertBefore(pager,wrap.nextSibling);
  const inp=$("input",tools),cnt=$(".count",tools);
  $$("th",tbl).forEach((th,i)=>{if(th.dataset.nosort!==undefined)return;th.classList.add("sortable");th.onclick=()=>{dir=(sortCol===i)?-dir:1;sortCol=i;$$("th",tbl).forEach(x=>x.classList.remove("asc","desc"));th.classList.add(dir===1?"asc":"desc");render()}});
  function val(r,i){const c=r.cells[i];if(!c)return"";const v=(c.dataset.sort||c.textContent).trim();const n=parseFloat(v.replace(/[^0-9.\-]/g,""));return(!isNaN(n)&&/^[\s\-\d.,%]+$/.test(v))?n:v.toLowerCase()}
  function render(){let f=rows.filter(r=>!q||r.textContent.toLowerCase().includes(q));
    if(sortCol>=0)f.sort((a,b)=>{const x=val(a,sortCol),y=val(b,sortCol);return(x>y?1:x<y?-1:0)*dir});
    const pages=Math.max(1,Math.ceil(f.length/size));page=Math.min(page,pages);rows.forEach(r=>r.style.display="none");
    f.slice((page-1)*size,page*size).forEach(r=>{r.style.display="";body.appendChild(r)});
    cnt.textContent=f.length+" of "+rows.length+" rows";
    pager.innerHTML="";if(pages>1){const mk=(t,p,dis,act)=>{const b=document.createElement("button");b.className="btn sm "+(act?"gold":"ghost");b.textContent=t;b.disabled=dis;b.onclick=()=>{page=p;render()};pager.appendChild(b)};
      mk("‹",page-1,page<=1);const lo=Math.max(1,page-2),hi=Math.min(pages,page+2);for(let p=lo;p<=hi;p++)mk(p,p,false,p===page);mk("›",page+1,page>=pages)}}
  inp.oninput=()=>{q=inp.value.toLowerCase().trim();page=1;render()};if(tbl.dataset.defaultSearch){inp.value=tbl.dataset.defaultSearch;q=inp.value.toLowerCase()}render();
});

/* quick-filter buttons that fill the first table search box */
$$("[data-search]").forEach(b=>b.addEventListener("click",()=>{const i=$(".table-tools input");if(i){i.value=b.dataset.search;i.dispatchEvent(new Event("input"))}}));
/* ---------- modal dialogs (reason / confirmation) ---------- */
$$("[data-open]").forEach(b=>b.addEventListener("click",e=>{e.preventDefault();const d=$("#"+b.dataset.open);if(d){if(b.dataset.action){const f=$("form",d);if(f)f.action=b.dataset.action}if(b.dataset.fill){const v=JSON.parse(b.dataset.fill);Object.keys(v).forEach(k=>{const el=d.querySelector("[name="+k+"]");if(!el)return;if(el.type==="checkbox")el.checked=!!v[k];else el.value=v[k]})}d.showModal()}}));
$$("dialog [data-close]").forEach(b=>b.addEventListener("click",e=>{e.preventDefault();b.closest("dialog").close()}));

/* ---------- check-all + selection counters ---------- */
$$("[data-checkall]").forEach(ca=>ca.addEventListener("change",()=>{$$(ca.dataset.checkall).forEach(c=>{if(!c.disabled&&c.closest("tr").style.display!=="none")c.checked=ca.checked});upd()}));
function upd(){$$("[data-selcount]").forEach(el=>{el.textContent=$$(el.dataset.selcount+":checked").length})}
document.addEventListener("change",e=>{if(e.target.matches("input[type=checkbox]"))upd()});upd();

/* ---------- password helpers ---------- */
$$("input[data-pw]").forEach(inp=>{const bar=document.createElement("div");bar.className="pwbar";bar.innerHTML="<i></i>";inp.parentNode.appendChild(bar);
  inp.addEventListener("input",()=>{const v=inp.value;let s=0;if(v.length>=8)s++;if(/[a-z]/.test(v))s++;if(/[A-Z]/.test(v))s++;if(/\d/.test(v))s++;if(/[^A-Za-z0-9]/.test(v))s++;const i=$("i",bar);i.style.width=(s*20)+"%";i.style.background=["#C0392B","#C0392B","#d97706","#F2B705","#1B7F79","#1B7F79"][s]})});
$$("[data-showpw]").forEach(b=>b.onclick=e=>{e.preventDefault();const i=$(b.dataset.showpw);i.type=i.type==="password"?"text":"password"});

/* ---------- charts ---------- */
const NAVY="#0B1F3A",GOLD="#F2B705",TEAL="#1B7F79",RED="#C0392B",SLATE="#5B6B84",BLUE="#2f6fb5";
const COL={PROMOTED:TEAL,REPEAT:RED,REVIEW:GOLD,DRAFT:"#b9b5a0",SUBMITTED:BLUE,FORWARDED:TEAL,PREDICTED:BLUE,CONFIRMED:GOLD,APPROVED:TEAL,RETURNED:"#d97706",STALE:RED,ADMIN:NAVY,REGISTRAR:GOLD,HOD:TEAL,LECTURER:BLUE,STUDENT:SLATE};
if(window.Chart){Chart.defaults.font.family="Segoe UI, system-ui, sans-serif";Chart.defaults.color="#14213D";
 $$("canvas[data-chart]").forEach(cv=>{const c=JSON.parse(cv.dataset.chart);const labels=Object.keys(c.data);
  new Chart(cv,{type:c.type||"doughnut",data:{labels,datasets:[{data:labels.map(k=>c.data[k]),backgroundColor:labels.map((k,i)=>COL[k]||[NAVY,GOLD,TEAL,RED,BLUE,SLATE][i%6]),borderRadius:c.type==="bar"?8:0,borderWidth:2,borderColor:"#fff"}]},
   options:{responsive:true,maintainAspectRatio:false,animation:{duration:900},plugins:{legend:{display:c.type!=="bar",position:"bottom"},title:{display:!!c.title,text:c.title,font:{size:14,weight:"700"}}},scales:c.type==="bar"?{y:{beginAtZero:true,ticks:{precision:0}},x:{grid:{display:false}}}:{}}})})}

/* ---------- marks grid (Lecturer) ---------- */
const grid=$("#marks-grid");
if(grid){
  const mid=grid.dataset.module;
  function calc(tr){const cat=tr.querySelector(".cat"),sa=tr.querySelector(".sa"),fin=tr.querySelector(".final");if(!cat||cat.readOnly)return;
    const c=cat.value.trim()===""?NaN:parseFloat(cat.value.replace(",",".")),s=sa.value.trim()===""?NaN:parseFloat(sa.value.replace(",","."));
    const okc=isNaN(c)||(c>=0&&c<=40),oks=isNaN(s)||(s>=0&&s<=60);cat.classList.toggle("bad",!okc);sa.classList.toggle("bad",!oks);cat.classList.toggle("good",!isNaN(c)&&okc);sa.classList.toggle("good",!isNaN(s)&&oks);
    if(!isNaN(c)&&!isNaN(s)&&okc&&oks){const f=Math.round((c+s)*100)/100;fin.textContent=f.toFixed(1);fin.dataset.v=f;tr.querySelector(".verdict").innerHTML=f>=50?"<span class='badge ok'>PASS</span>":"<span class='badge danger'>FAIL</span>"}else{fin.textContent="—";fin.dataset.v="";tr.querySelector(".verdict").innerHTML=""}
    progress()}
  function progress(){const rows=$$("tbody tr",grid);const editable=rows.filter(r=>r.querySelector(".cat")&&!r.querySelector(".cat").readOnly);const done=editable.filter(r=>r.querySelector(".final").dataset.v!=="").length;
    const bar=$("#fill-progress");if(bar){bar.style.width=(editable.length?done/editable.length*100:100)+"%"}const t=$("#fill-text");if(t)t.textContent=done+" of "+editable.length+" editable rows complete"}
  $$("tbody tr",grid).forEach(tr=>{$$("input",tr).forEach(i=>i.addEventListener("input",()=>calc(tr)));calc(tr)});
  grid.addEventListener("keydown",e=>{if(e.key==="Enter"&&e.target.matches("input")){e.preventDefault();const ins=$$("input:not([readonly])",grid);const i=ins.indexOf(e.target);if(ins[i+1])ins[i+1].focus()}});
  const entries=()=>$$("tbody tr",grid).filter(r=>r.querySelector(".cat")&&!r.querySelector(".cat").readOnly).map(r=>({enrollment_id:r.dataset.enrollment,cat:r.querySelector(".cat").value,sa:r.querySelector(".sa").value}));
  $("#btn-save").onclick=async e=>{const b=e.target;b.disabled=true;const j=await postJSON(`/lecturer/module/${mid}/save`,{entries:entries()});b.disabled=false;toast(j.message||"Error",j.ok?"success":"danger")};
  $("#btn-submit").onclick=async e=>{if(!confirm("Save and submit the completed marks to the HoD? Submitted marks become READ-ONLY until the HoD returns them."))return;const b=e.target;b.disabled=true;
    let j=await postJSON(`/lecturer/module/${mid}/save`,{entries:entries()});if(!j.ok){toast(j.message,"danger");b.disabled=false;return}
    j=await postJSON(`/lecturer/module/${mid}/submit`,{});toast(j.message,j.ok?"success":"danger");b.disabled=false;if(j.ok)setTimeout(()=>location.reload(),1400)};
}

/* ---------- run predictions (single / batch) with live progress ---------- */
const runner=$("#run-panel");
if(runner){
  const out=$("#run-results"),bar=$("#run-bar"),txt=$("#run-text");
  async function runIds(ids){out.innerHTML="";let ok=0,bad=0;bar.parentNode.style.display="block";
    for(let i=0;i<ids.length;i++){txt.textContent=`Running ${i+1} of ${ids.length}…`;bar.style.width=(i/ids.length*100)+"%";
      const j=await postJSON("/api/predictions/run",{student_id:ids[i]});const li=document.createElement("tr");
      if(j.ok){ok++;li.innerHTML=`<td>${esc(j.code)}</td><td>${esc(j.name)}</td><td><span class='badge ok'>SCORED</span> <span class='badge ${j.label==="PROMOTED"?"ok":j.label==="REPEAT"?"danger":"gold"}'>${esc(j.label)}</span></td><td class='small'>${esc(j.message)}</td><td><a class='btn sm gold' href='${j.url}'>Open</a></td>`}
      else{bad++;li.innerHTML=`<td>${esc(j.code||"")}</td><td>${esc(j.name||"")}</td><td><span class='badge danger'>BLOCKED</span></td><td class='small'>${esc(j.message)}</td><td></td>`}
      out.appendChild(li)}
    bar.style.width="100%";txt.textContent=`Finished: ${ok} predicted, ${bad} blocked. Nothing was guessed for blocked students.`;toast(`${ok} predicted, ${bad} blocked`,bad?"warning":"success");$("#run-table").style.display="table"}
  $("#btn-run-selected").onclick=()=>{const ids=$$(".pick:checked").map(c=>+c.value);if(!ids.length){toast("Select at least one student","warning");return}runIds(ids)};
  $$(".run-one").forEach(b=>b.onclick=()=>runIds([+b.dataset.id]));
  $("#btn-select-ready").onclick=()=>{$$(".pick").forEach(c=>{c.checked=!c.disabled&&c.dataset.ready==="1"});upd()};
}
/* accessibility: link every <label> to the control that follows it */
let uid=0;$$(".field").forEach(f=>{const l=f.querySelector(":scope > label");const c=f.querySelector("input:not([type=hidden]),select,textarea");if(l&&c&&!l.htmlFor){if(!c.id)c.id="f"+(++uid);l.htmlFor=c.id}});
/* HoD: Forward is enabled only when something is selected AND verification is ticked */
const fw=$("#btn-forward");if(fw){const chk=()=>{fw.disabled=!($("#verified").checked&&$$(".sel:checked").length>0)};document.addEventListener("change",chk);chk()}
/* auto-hide inline success alerts are not used; keyboard: "/" focuses first table search */
document.addEventListener("keydown",e=>{if(e.key==="/"&&!/input|textarea|select/i.test(document.activeElement.tagName)){const s=$(".table-tools input");if(s){e.preventDefault();s.focus()}}});
})();
