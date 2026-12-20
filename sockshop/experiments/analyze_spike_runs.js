// 台数固定 (HPA 無し) の 15 s 系列で、Java 等の Pod の「単発の跳ね」が何秒続くかを数える (2026-12-18 作成、ノートPC)。
// 跳ね = その (サイクル・点・台数・Pod) の usage_mc の中央値 + 0.7×枠 を超えた区間。0.7×枠 = HPA 70% で 1 台増える量。
// 使い方: node analyze_spike_runs.js results-mix-cpu3b-series.csv rightsize-ss-k3.csv > analysis-spike-runs.txt
// 用途: HPA の増設窓 (scaleUp stabilizationWindow) の長さの根拠 (PLAN-ss-hpa1.md §3)。
const fs=require('fs');const [,,ser,rs]=process.argv;
const fr={};fs.readFileSync(rs,'utf8').trim().split('\n').slice(1).forEach(l=>{const[c,m]=l.split(',');fr[c]=+m});
const rows=fs.readFileSync(ser,'utf8').trim().split('\n');const h=rows[0].split(',');const ix=n=>h.indexOf(n);
const g={};for(const l of rows.slice(1)){const a=l.split(',');const c=a[ix('container')];if(!['carts','orders','shipping','queue-master','payment','user'].includes(c))continue;
 const k=[a[ix('cycle')],a[ix('point')],a[ix('replicas')],a[ix('pod')],c].join('|');(g[k]=g[k]||[]).push({t:+a[ix('t_from_off')],dt:+a[ix('dt_s')],u:+a[ix('usage_mc')]});}
const res={};
for(const[k,s]of Object.entries(g)){const c=k.split('|')[4];s.sort((x,y)=>x.t-y.t);const med=[...s.map(x=>x.u)].sort((a,b)=>a-b)[Math.floor(s.length/2)];const th=med+0.7*fr[c];
 let run=0;const R=res[c]=res[c]||{n:0,spk:0,runs:[]};for(const x of s){R.n++;if(x.u>th){R.spk++;run+=x.dt}else{if(run>0)R.runs.push(run);run=0}}if(run>0)R.runs.push(run);}
for(const[c,R]of Object.entries(res)){const r=R.runs.sort((a,b)=>a-b);const q=p=>r.length?r[Math.min(r.length-1,Math.floor(p*r.length))].toFixed(0):'-';
 console.log(c.padEnd(13),'枠',String(fr[c]).padStart(4)+'m','跳ねの割合',(100*R.spk/R.n).toFixed(1).padStart(4)+'%','回数',String(r.length).padStart(3),'続いた秒: 中央',q(0.5).padStart(3),' 90%',q(0.9).padStart(3),' 最長',(r.length?r[r.length-1].toFixed(0):'-').padStart(3));}
