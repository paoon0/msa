// DSB socialNetwork/wrk2/scripts/social-network/mixed-workload.lua (commit 6ecb097) を k6 に書き写したもの。
// 違い: noConnectionReuse: true (毎回 TCP 接続を張り直す = 案 B)。300 回/s 一定 10 分 (前回の wrk2 -R 300 -d 600 と同じ)。
import http from 'k6/http';
const BASE = 'http://nginx-thrift:8080';
const MAX_USER = 962;
const CH = 'qwertyuiopasdfghjklzxcvbnmQWERTYUIOPASDFGHJKLZXCVBNM1234567890';
const DEC = '1234567890';
export const options = {
  noConnectionReuse: true,
  scenarios: { mixed: { executor: 'constant-arrival-rate', rate: 300, timeUnit: '1s', duration: '10m',
    preAllocatedVUs: 100, maxVUs: 400 } },
};
const ri = (a, b) => a + Math.floor(Math.random() * (b - a + 1));     // Lua math.random(a,b) と同じ (両端含む)
const rs = (n, set) => { let s = ''; for (let i = 0; i < n; i++) s += set[ri(0, set.length - 1)]; return s; };
const H = { headers: { 'Content-Type': 'application/x-www-form-urlencoded' } };
function compose() {
  const u = ri(0, MAX_USER - 1);
  let text = rs(256, CH);
  const nm = ri(0, 5), nu = ri(0, 5), nmed = ri(0, 4);
  for (let i = 0; i <= nm; i++) { let m; do { m = ri(0, MAX_USER - 1); } while (m === u); text += ' @username_' + m; }
  for (let i = 0; i <= nu; i++) text += ' http://' + rs(64, CH);
  const ids = [], types = [];
  for (let i = 0; i <= nmed; i++) { ids.push('"' + rs(18, DEC) + '"'); types.push('"png"'); }
  const body = `username=username_${u}&user_id=${u}&text=${text}&media_ids=[${ids.join(',')}]&media_types=[${types.join(',')}]&post_type=0`;
  return http.post(`${BASE}/wrk2-api/post/compose`, body, Object.assign({ tags: { kind: 'compose' } }, H));
}
function read(kind) {
  const u = ri(0, MAX_USER - 1), start = ri(0, 100);
  return http.get(`${BASE}/wrk2-api/${kind}/read?user_id=${u}&start=${start}&stop=${start + 10}`, Object.assign({ tags: { kind } }, H));
}
export default function () {
  const c = Math.random();
  if (c < 0.60) read('home-timeline'); else if (c < 0.90) read('user-timeline'); else compose();
}
