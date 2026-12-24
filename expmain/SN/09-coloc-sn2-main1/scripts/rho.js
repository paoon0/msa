// SN の ρ 計測用の k6 (2026-12-08 作成)。warm-smoke/mixed.js (DSB mixed-workload.lua の書き写し) から作った。
// 変更点 (アヌビス審査 2026-12-07 の必須 2・3、ユーザ「2は分けるようにしてほしい」):
//   * U (ある人の投稿一覧の読み) と C (投稿) を別々の流し口 (シナリオ) にする。どちらも constant-arrival-rate (開ループ) で、
//     毎秒 RATE_U 回・RATE_C 回をそれぞれ守る。OB の checkout.js が buy と view を分けているのと同じ形。率が 0 の方は作らない。
//   * 種類別の成功数・失敗数・取りこぼし・応答時間を出す (末尾の @@@K6_SUMMARY@@@ の 1 行 JSON)。
//   * 要求に name タグを付ける (user-timeline-read / compose)。k6 は URL ごとに別の集計項目を作るので、
//     user_id と start が毎回違う読みの URL で項目が 80 万個に増え、k6 のメモリが 1.9GB になっていた。送る URL 自体は変えない。
//   * k6 が負荷を出し始めた時刻を @@@K6_START@@@ <unix ms> で出す (計測窓の起点に使う)。
// 2026-12-08 追加 (アヌビス最終確認、ユーザ「obと同じように」): OB の checkout.js と同じ「計測窓だけの数」を出す。
//   * 長さを DUR ではなく WARMUP (捨てる秒数) + MEASURE (記録する秒数) で渡す。シナリオの長さ = WARMUP + MEASURE。
//   * 開始から WARMUP 秒たった後に「開始した」回を数える (u_started / c_started)。完了は待たない
//     (完了数で数えると、窓の終わりに走っていて打ち切られた回が取りこぼしに化けるため。OB と同じ)。
//     ⇒ 窓の取りこぼし dropped_win = 率 × MEASURE − 窓で開始した回数。OB の除外規則 (目標 × 180 s の 1% 超) はこれで判定する。
//   * 窓の中の要求だけの成功・失敗・応答時間 (p50/p95/p99) も別に数える。全体 (慣らし込み) の数も参考に残す。
// 変えていないもの: 要求の中身 (読む人・位置・投稿本文の作り方)、CLOSE_EVERY (既定 20)、H (home-timeline) は使わない。
import http from 'k6/http';
import { Trend, Counter } from 'k6/metrics';
const BASE = 'http://nginx-thrift:8080';
const MAX_USER = 962;
const CH = 'qwertyuiopasdfghjklzxcvbnmQWERTYUIOPASDFGHJKLZXCVBNM1234567890';
const DEC = '1234567890';
const RATE_U = parseInt(__ENV.RATE_U || '0'), RATE_C = parseInt(__ENV.RATE_C || '0');
const WARMUP = parseInt(__ENV.WARMUP || '0'), MEASURE = parseInt(__ENV.MEASURE || '240');
const DUR = `${WARMUP + MEASURE}s`;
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
// 計測窓だけの数 (u = 読み、c = 投稿)
const W = {
  u: { started: new Counter('u_started'), reqs: new Counter('u_reqs'), failed: new Counter('u_failed'), dur: new Trend('u_dur', true) },
  c: { started: new Counter('c_started'), reqs: new Counter('c_reqs'), failed: new Counter('c_failed'), dur: new Trend('c_dur', true) },
};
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
export function setup() { const start = Date.now(); console.log('@@@K6_START@@@ ' + start); return { start: start }; }
// 窓に入っていれば開始を数え、要求を送り、窓の中なら結果も数える
function counted(w, data, send) {
  const measuring = (Date.now() - data.start) / 1000 >= WARMUP;
  if (measuring) w.started.add(1);
  const r = send();
  if (measuring) {
    w.reqs.add(1); w.dur.add(r.timings.duration);
    if (r.status >= 400 || r.status === 0) w.failed.add(1);
  }
}
export function composeFlow(data) {
  const u = ri(0, MAX_USER - 1);
  let text = rs(256, CH);
  const nm = ri(0, 5), nu = ri(0, 5), nmed = ri(0, 4);
  for (let i = 0; i <= nm; i++) { let m; do { m = ri(0, MAX_USER - 1); } while (m === u); text += ' @username_' + m; }
  for (let i = 0; i <= nu; i++) text += ' http://' + rs(64, CH);
  const ids = [], types = [];
  for (let i = 0; i <= nmed; i++) { ids.push('"' + rs(18, DEC) + '"'); types.push('"png"'); }
  const body = `username=username_${u}&user_id=${u}&text=${text}&media_ids=[${ids.join(',')}]&media_types=[${types.join(',')}]&post_type=0`;
  counted(W.c, data, () => http.post(`${BASE}/wrk2-api/post/compose`, body, prm('compose')));
}
export function uread(data) {
  const u = ri(0, MAX_USER - 1), start = ri(0, 100);
  counted(W.u, data, () => http.get(`${BASE}/wrk2-api/user-timeline/read?user_id=${u}&start=${start}&stop=${start + 10}`, prm('user-timeline-read')));
}
export function handleSummary(d) {
  const out = { rate_u: RATE_U, rate_c: RATE_C, warmup_s: WARMUP, measure_s: MEASURE, close_every: CLOSE_EVERY,
    k6_start_ms: (d.setup_data && d.setup_data.start) || null, k6_summary_ms: Date.now() };
  const v = (m, k) => (d.metrics[m] && d.metrics[m].values[k] != null) ? d.metrics[m].values[k] : null;
  for (const [s, p, rate] of [['uread', 'u', RATE_U], ['compose', 'c', RATE_C]]) {
    if (!sc[s]) continue;
    const g = (m) => (d.metrics[`${m}{scenario:${s}}`] || {}).values || {};
    const started = v(`${p}_started`, 'count') || 0, reqs = v(`${p}_reqs`, 'count') || 0, failed = v(`${p}_failed`, 'count') || 0;
    out[s] = {
      // 計測窓だけ (判定・解析はこちら)
      started_win: started, achieved: MEASURE ? started / MEASURE : null,
      dropped_win: Math.max(0, Math.round(rate * MEASURE - started)),
      reqs_win: reqs, failed_win: failed, failed_rate_win: reqs ? failed / reqs : 0,
      p50_ms: v(`${p}_dur`, 'med'), p95_ms: v(`${p}_dur`, 'p(95)'), p99_ms: v(`${p}_dur`, 'p(99)'), max_ms: v(`${p}_dur`, 'max'),
      // 全体 (慣らし込み。参考)
      reqs: g('http_reqs').count || 0, failed_rate: g('http_req_failed').rate || 0, dropped: g('dropped_iterations').count || 0,
      p95_ms_all: g('http_req_duration')['p(95)'],
    };
  }
  return { stdout: '@@@K6_SUMMARY@@@ ' + JSON.stringify(out) + '\n' };
}
