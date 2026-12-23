// SN 読み取り負荷 (home-timeline / user-timeline を半々)。開ループ: ramping-arrival-rate
import http from 'k6/http';
import { check } from 'k6';
const BASE = 'http://nginx-thrift:8080';
export const options = {
  scenarios: { read: { executor: 'ramping-arrival-rate', startRate: 30, timeUnit: '1s',
    preAllocatedVUs: 50, maxVUs: 400,
    stages: [ { target: 30, duration: '2m' }, { target: 300, duration: '4m' }, { target: 300, duration: '4m' } ] } },
};
export default function () {
  let u = Math.floor(Math.random() * 962);
  if (u === 1) u = 0;
  const kind = Math.random() < 0.5 ? 'home-timeline' : 'user-timeline';
  const r = http.get(`${BASE}/wrk2-api/${kind}/read?user_id=${u}&start=0&stop=10`, { tags: { kind } });
  check(r, { '200': (x) => x.status === 200 });
}
