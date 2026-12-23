// SN の ρ 計測用の k6 (2026-12-08 作成)。warm-smoke/mixed.js (DSB mixed-workload.lua の書き写し) から作った。
// 変更点 (アヌビス審査 2026-12-07 の必須 2・3、ユーザ「2は分けるようにしてほしい」):
//   * U (ある人の投稿一覧の読み) と C (投稿) を別々の流し口 (シナリオ) にする。どちらも constant-arrival-rate (開ループ) で、
//     毎秒 RATE_U 回・RATE_C 回をそれぞれ守る。OB の checkout.js が buy と view を分けているのと同じ形。率が 0 の方は作らない。
//   * 種類別の成功数・失敗数・取りこぼし・応答時間を出す (末尾の @@@K6_SUMMARY@@@ の 1 行 JSON)。
//   * 要求に name タグを付ける (user-timeline-read / compose)。k6 は URL ごとに別の集計項目を作るので、
//     user_id と start が毎回違う読みの URL で項目が 80 万個に増え、k6 のメモリが 1.9GB になっていた。送る URL 自体は変えない。
//   * k6 が負荷を出し始めた時刻を @@@K6_START@@@ <unix ms> で出す (計測窓の起点に使う)。
// 変えていないもの: 要求の中身 (読む人・位置・投稿本文の作り方)、CLOSE_EVERY (既定 20)、H (home-timeline) は使わない。
import http from 'k6/http';
const BASE = 'http://nginx-thrift:8080';
const MAX_USER = 962;
const CH = 'qwertyuiopasdfghjklzxcvbnmQWERTYUIOPASDFGHJKLZXCVBNM1234567890';
const DEC = '1234567890';
const RATE_U = parseInt(__ENV.RATE_U || '0'), RATE_C = parseInt(__ENV.RATE_C || '0');
const DUR = __ENV.DUR || '4m';
const sc = {}, th = {};
const mk = (rate, exec) => ({ executor: 'constant-arrival-rate', exec, rate, timeUnit: '1s', duration: DUR,
  preAllocatedVUs: Math.max(20, Math.ceil(rate / 4)), maxVUs: parseInt(__ENV.MAX_VUS || '2000') });
if (RATE_U > 0) sc.uread = mk(RATE_U, 'uread');
if (RATE_C > 0) sc.compose = mk(RATE_C, 'composeFlow');
// 種類別の数を要約に出すための「しきい値」(常に合格する条件。判定ではなく、内訳を集計させるためだけに置く)
for (const s of Object.keys(sc)) {
  th[`http_reqs{scenario:${s}}`] = ['count>=0'];
  th[`http_req_failed{scenario:${s}}`] = ['rate>=0'];
  th[`http_req_duration{scenario:${s}}`] = ['p(95)>=0'];
  th[`dropped_iterations{scenario:${s}}`] = ['count>=0'];
}
export const options = { scenarios: sc, thresholds: th, summaryTrendStats: ['avg', 'med', 'p(95)', 'p(99)', 'max'] };
const ri = (a, b) => a + Math.floor(Math.random() * (b - a + 1));
const rs = (n, set) => { let s = ''; for (let i = 0; i < n; i++) s += set[ri(0, set.length - 1)]; return s; };
const CLOSE_EVERY = parseInt(__ENV.CLOSE_EVERY || '20') || 0;
let nReq = 0;
function prm(name) {
  nReq += 1;
  const h = { 'Content-Type': 'application/x-www-form-urlencoded' };
  if (CLOSE_EVERY > 0 && nReq % CLOSE_EVERY === 0) h['Connection'] = 'close';
  return { headers: h, tags: { name } };
}
export function setup() { console.log('@@@K6_START@@@ ' + Date.now()); }
export function composeFlow() {
  const u = ri(0, MAX_USER - 1);
  let text = rs(256, CH);
  const nm = ri(0, 5), nu = ri(0, 5), nmed = ri(0, 4);
  for (let i = 0; i <= nm; i++) { let m; do { m = ri(0, MAX_USER - 1); } while (m === u); text += ' @username_' + m; }
  for (let i = 0; i <= nu; i++) text += ' http://' + rs(64, CH);
  const ids = [], types = [];
  for (let i = 0; i <= nmed; i++) { ids.push('"' + rs(18, DEC) + '"'); types.push('"png"'); }
  const body = `username=username_${u}&user_id=${u}&text=${text}&media_ids=[${ids.join(',')}]&media_types=[${types.join(',')}]&post_type=0`;
  http.post(`${BASE}/wrk2-api/post/compose`, body, prm('compose'));
}
export function uread() {
  const u = ri(0, MAX_USER - 1), start = ri(0, 100);
  http.get(`${BASE}/wrk2-api/user-timeline/read?user_id=${u}&start=${start}&stop=${start + 10}`, prm('user-timeline-read'));
}
export function handleSummary(d) {
  const out = { rate_u: RATE_U, rate_c: RATE_C, dur: DUR };
  for (const s of Object.keys(sc)) {
    const g = (m) => (d.metrics[`${m}{scenario:${s}}`] || {}).values || {};
    out[s] = { reqs: g('http_reqs').count || 0, failed_rate: g('http_req_failed').rate || 0, dropped: g('dropped_iterations').count || 0,
      p50_ms: g('http_req_duration').med, p95_ms: g('http_req_duration')['p(95)'], p99_ms: g('http_req_duration')['p(99)'] };
  }
  return { stdout: '@@@K6_SUMMARY@@@ ' + JSON.stringify(out) + '\n' };
}
