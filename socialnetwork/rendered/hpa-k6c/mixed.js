// DSB socialNetwork/wrk2/scripts/social-network/mixed-workload.lua (commit 6ecb097) を k6 に書き写したもの。
// 違い (2026-11-24、hpa-k6b から変更): 毎回の張り直しをやめ、OB の k6 (km2/experiments/k6/checkout.js) と同じ CLOSE_EVERY 方式。
//   VU ごとに要求 N 回に 1 回だけ "Connection: close" を付けて接続を閉じる (既定 N = 20 = OB の mix-cpu5・pdist-k3 と同じ)。
//   SN は 1 周 = 要求 1 回なので、OB と「要求 20 回に 1 回」でそろえている。300 回/s 一定 10 分は hpa-k6b と同じ。
import http from 'k6/http';
const BASE = 'http://nginx-thrift:8080';
const MAX_USER = 962;
const CH = 'qwertyuiopasdfghjklzxcvbnmQWERTYUIOPASDFGHJKLZXCVBNM1234567890';
const DEC = '1234567890';
export const options = {
  scenarios: { mixed: { executor: 'constant-arrival-rate', rate: 300, timeUnit: '1s', duration: '10m',
    preAllocatedVUs: 100, maxVUs: 400 } },
};
const ri = (a, b) => a + Math.floor(Math.random() * (b - a + 1));     // Lua math.random(a,b) と同じ (両端含む)
const rs = (n, set) => { let s = ''; for (let i = 0; i < n; i++) s += set[ri(0, set.length - 1)]; return s; };
const CLOSE_EVERY = parseInt(__ENV.CLOSE_EVERY || '20') || 0;
let nReq = 0;   // VU ごとの要求の通し番号 (OB の checkout.js の prm() と同じ数え方)
function hdr() {
  nReq += 1;
  const h = { 'Content-Type': 'application/x-www-form-urlencoded' };
  if (CLOSE_EVERY > 0 && nReq % CLOSE_EVERY === 0) h['Connection'] = 'close';
  return { headers: h };
}
function compose() {
  const u = ri(0, MAX_USER - 1);
  let text = rs(256, CH);
  const nm = ri(0, 5), nu = ri(0, 5), nmed = ri(0, 4);
  for (let i = 0; i <= nm; i++) { let m; do { m = ri(0, MAX_USER - 1); } while (m === u); text += ' @username_' + m; }
  for (let i = 0; i <= nu; i++) text += ' http://' + rs(64, CH);
  const ids = [], types = [];
  for (let i = 0; i <= nmed; i++) { ids.push('"' + rs(18, DEC) + '"'); types.push('"png"'); }
  const body = `username=username_${u}&user_id=${u}&text=${text}&media_ids=[${ids.join(',')}]&media_types=[${types.join(',')}]&post_type=0`;
  return http.post(`${BASE}/wrk2-api/post/compose`, body, Object.assign({ tags: { kind: 'compose' } }, hdr()));
}
function read(kind) {
  const u = ri(0, MAX_USER - 1), start = ri(0, 100);
  return http.get(`${BASE}/wrk2-api/${kind}/read?user_id=${u}&start=${start}&stop=${start + 10}`, Object.assign({ tags: { kind } }, hdr()));
}
export default function () {
  const c = Math.random();
  if (c < 0.60) read('home-timeline'); else if (c < 0.90) read('user-timeline'); else compose();
}
