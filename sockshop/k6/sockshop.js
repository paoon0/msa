// Sock Shop 用の開ループ負荷 (k6 constant-arrival-rate)。km2/experiments/k6/checkout.js (Online Boutique) と同じ作り。
//
// 【2種類の利用者】
//   購入型(buy)   : 1周 = GET /login (Basic 認証) → POST /cart → POST /orders → DELETE /cart  (4 req/周)
//                   front-end → user (ログイン、注文時の住所・カード)、carts、orders → payment / shipping → rabbitmq → queue-master
//                   注文してもカートは空にならないので DELETE /cart で空にする (しないとカートが育ち、金額 100 超で payment が拒否する)。
//   閲覧型(browse): 1周 = GET /catalogue?size=6&page=n → GET /catalogue/{id}  (2 req/周)。買わない。front-end → catalogue → catalogue-db
// 【ユーザ】全 VU が同じユーザだとカートを取り合うので、setup() で NUSERS 人を登録 (住所・カード付き) し、VU ごとに割り当てる。
//   ユーザ名は実行ごとに接頭辞を変える。NUSERS は購入型の maxVUs 以上にする。
//   USER_PREFIX と REGISTER=0 を渡すと登録を省き、登録済みの利用者を使い回す (カートは 1 周ごとに空にするので育たない)。
// 【計測窓】最初の WARMUP 秒を捨て、MEASURE 秒だけをカスタム指標に記録。dropped_win = RATE×MEASURE − 窓内で開始できた周。
import http from 'k6/http';
import encoding from 'k6/encoding';
import { Trend, Counter } from 'k6/metrics';

const BASE     = __ENV.BASE     || 'http://front-end:80';
const RATE     = parseInt(__ENV.RATE     || '10');    // 購入型 [周/秒]
const BROWSE   = parseInt(__ENV.BROWSE_RATE || '0');  // 閲覧型 [周/秒]。0 で無効
const WARMUP   = parseInt(__ENV.WARMUP   || '30');
const MEASURE  = parseInt(__ENV.MEASURE  || '180');
const PRE_VUS  = parseInt(__ENV.PRE_VUS  || '100');
const MAX_VUS  = parseInt(__ENV.MAX_VUS  || '1000');
const NUSERS   = parseInt(__ENV.NUSERS   || String(MAX_VUS));
// 接頭辞は setup() で 1 回だけ決めて data で各 VU に渡す (init は VU ごとに走るので、ここで時刻から作ると VU ごとにずれる)
const env = (k, d) => (__ENV[k] && !__ENV[k].startsWith('__')) ? __ENV[k] : d;   // Job の埋め残し (__PREFIX__ 等) は未指定扱い
const PREFIX_ENV = env('USER_PREFIX', '');
// REGISTER=0 なら登録を省き、USER_PREFIX の利用者 (先に登録済み) を使う (2026-10-19)。
// 測定スクリプトはサイクルの慣らしで 1 回だけ登録し、各点では省く (点ごとの登録は計測直前に user・user-db へ余計な仕事を足し、user-db を点ごとに大きくする)
const REGISTER = env('REGISTER', '1') !== '0';
const CLOSE_EVERY = parseInt(env('CLOSE_EVERY', '0')) || 0;
let nReq = 0;
// 計測用のリクエストの params に、CLOSE_EVERY 回に 1 回だけ Connection: close を足す (VU ごとの数え上げ)
function cl(params) {
  nReq += 1;
  if (CLOSE_EVERY <= 0 || nReq % CLOSE_EVERY !== 0) return params;
  const p = Object.assign({}, params || {});
  p.headers = Object.assign({}, p.headers || {}, { Connection: 'close' });
  return p;
}

// 安い商品だけ (1 個 18 ドル以下。payment は 100 超を拒否する)
const items = ['3395a43e-2d88-40de-b95f-e00e1502085b', '510a0d7e-8e83-4193-b483-e27e09ddc34d',
               '808a2de1-1aaa-4c25-a9b9-6612e8f29a38', '819e1fbf-8b7e-4f6d-811f-693534916a8b',
               '837ab141-399e-4c1f-9abc-bace40296bac', 'a0a4f044-b040-410d-8ead-4de0446aec7e',
               'd3588630-ad8e-49df-bbd7-3167f7efb246', 'zzz4f044-b040-410d-8ead-4de0446aec7e'];
const allItems = items.concat(['03fef6ac-1896-4ce8-bd69-b798f85c6e0b']);   // 閲覧は全 9 商品
const JSONH = { headers: { 'Content-Type': 'application/json' } };

const mDur   = new Trend('m_req_duration', true);
const mLogin = new Trend('m_login', true);
const mCart  = new Trend('m_cart', true);
const mOrder = new Trend('m_order', true);
const mStart = new Counter('m_started');
const mReqs  = new Counter('m_reqs');
const mIters = new Counter('m_iters');
const mFail  = new Counter('m_failed');
const mOrdFail = new Counter('m_order_failed');
const mbStart = new Counter('mb_started');
const mbDur   = new Trend('mb_duration', true);
const mbFail  = new Counter('mb_failed');
const mbReqs  = new Counter('mb_reqs');
// 2026-12-23 追加: 計測窓の中で新しく接続を張った要求の数 (timings.connecting > 0)。CLOSE_EVERY=20 なら 約「要求数 ÷ 20 + VU 数」になるはず
const mConn = new Counter('m_newconn');   // 2026-11-07 追加: 閲覧 1 周 = 2 リクエストなので、失敗率の分母にリクエスト数を出す

export const options = {
  discardResponseBodies: true,
  // 1 周ごとに接続を張り直す (2026-10-19)。使い回すと front-end を増やしても新しい Pod に負荷が来ない (probe10 試験で新 Pod 1m)
  // CLOSE_EVERY > 0 のときは使い回し、N リクエストに 1 回だけ Connection: close で張り直す (2026-12-23 ユーザ「20リクエストに1回にしよう」、
  // OB km2/experiments/k6/checkout.js・SN rho-sn/rho.js の CLOSE_EVERY=20 と同じ)。既定 0 = 従来どおり 1 周ごと
  noVUConnectionReuse: CLOSE_EVERY <= 0,
  setupTimeout: '600s',
  summaryTrendStats: ['avg', 'med', 'p(90)', 'p(95)', 'p(99)', 'max'],
  scenarios: scenarios(),
};

function scenarios() {
  const dur = `${WARMUP + MEASURE}s`;
  const sc = {};
  const total = Math.max(1, RATE) + Math.max(0, BROWSE);
  const share = (n, x) => (RATE > 0 && BROWSE > 0) ? Math.max(10, Math.round(n * x / total)) : n;
  if (RATE > 0) sc.buy = { executor: 'constant-arrival-rate', exec: 'buyFlow', rate: RATE, timeUnit: '1s', duration: dur,
                           preAllocatedVUs: share(PRE_VUS, RATE), maxVUs: Math.min(NUSERS, share(MAX_VUS, RATE)) };
  if (BROWSE > 0) sc.browse = { executor: 'constant-arrival-rate', exec: 'browseFlow', rate: BROWSE, timeUnit: '1s', duration: dur,
                                preAllocatedVUs: share(PRE_VUS, BROWSE), maxVUs: share(MAX_VUS, BROWSE) };
  return sc;
}

export function setup() {
  const PREFIX = PREFIX_ENV || `k6${Date.now() % 100000000}`;
  let ok = 0;
  if (!REGISTER && !PREFIX_ENV) throw new Error('REGISTER=0 には USER_PREFIX (登録済みの接頭辞) が要る');
  if (RATE > 0 && !REGISTER) {
    console.log(`setup: 登録を省略 (prefix ${PREFIX}、登録済みの ${NUSERS} 人を使う)`);
  } else if (RATE > 0) {
    for (let i = 0; i < NUSERS; i++) {
      const jar = http.cookieJar();
      jar.clear(BASE);
      const u = `${PREFIX}-${i}`;
      const r = http.post(`${BASE}/register`, JSON.stringify({ username: u, password: 'pw', email: `${u}@x.y`, firstName: 'K', lastName: 'Six' }), JSONH);
      const a = http.post(`${BASE}/addresses`, JSON.stringify({ number: '1', street: 'S', city: 'C', postcode: 'P', country: 'X' }), JSONH);
      const c = http.post(`${BASE}/cards`, JSON.stringify({ longNum: '4111111111111111', expires: '12/30', ccv: '123' }), JSONH);
      if (r.status === 200 && a.status === 200 && c.status === 200) ok++;
    }
    console.log(`setup: ${ok}/${NUSERS} users registered (prefix ${PREFIX})`);
  }
  const start = Date.now();
  console.log(`@@@K6_START@@@ ${start}`);   // 負荷の開始時刻 [ms]。測定スクリプトが計測窓 = start + WARMUP 〜 + MEASURE を出す
  return { start: start, ok: ok, prefix: PREFIX };
}

export function buyFlow(data) {
  const measuring = (Date.now() - data.start) / 1000 >= WARMUP;
  if (measuring) mStart.add(1);
  const u = `${data.prefix}-${(__VU - 1) % NUSERS}`;
  http.cookieJar().clear(BASE);                 // 前の周のセッションを残さない
  const it = items[Math.floor(Math.random() * items.length)];
  const rs = [];
  rs.push(http.get(`${BASE}/login`, cl({ headers: { Authorization: 'Basic ' + encoding.b64encode(`${u}:pw`) } })));
  rs.push(http.post(`${BASE}/cart`, JSON.stringify({ id: it }), cl(JSONH)));
  rs.push(http.post(`${BASE}/orders`, null, cl()));
  rs.push(http.del(`${BASE}/cart`, null, cl()));
  if (measuring) {
    mLogin.add(rs[0].timings.duration);
    mCart.add(rs[1].timings.duration);
    mOrder.add(rs[2].timings.duration);
    if (rs[2].status !== 201) mOrdFail.add(1);
    for (const r of rs) {
      if (r.timings.connecting > 0) mConn.add(1);
      mDur.add(r.timings.duration);
      mReqs.add(1);
      if (r.status >= 400 || r.status === 0) mFail.add(1);
    }
    mIters.add(1);
  }
}

export function browseFlow(data) {
  const measuring = (Date.now() - data.start) / 1000 >= WARMUP;
  if (measuring) mbStart.add(1);
  const p = allItems[Math.floor(Math.random() * allItems.length)];
  const rs = [http.get(`${BASE}/catalogue?size=6&page=${1 + Math.floor(Math.random() * 2)}`, cl()), http.get(`${BASE}/catalogue/${p}`, cl())];
  if (measuring) {
    for (const r of rs) {
      if (r.timings.connecting > 0) mConn.add(1);
      mbDur.add(r.timings.duration);
      mbReqs.add(1);
      if (r.status >= 400 || r.status === 0) mbFail.add(1);
    }
  }
}

export function handleSummary(data) {
  const m = data.metrics;
  const g = (x, k) => (m[x] && m[x].values[k] != null) ? m[x].values[k] : null;
  const reqs = g('m_reqs', 'count') || 0, iters = g('m_iters', 'count') || 0, fail = g('m_failed', 'count') || 0;
  const started = g('m_started', 'count') || 0, bStarted = g('mb_started', 'count') || 0;
  const out = {
    target_rate: RATE, measure_s: MEASURE, iters: iters, iter_rate: iters / MEASURE, reqs: reqs, rps: reqs / MEASURE,
    dropped: g('dropped_iterations', 'count') || 0,
    dropped_win: RATE > 0 ? Math.max(0, Math.round(RATE * MEASURE - started)) : 0,
    started: started, failed_rate: reqs ? fail / reqs : 0, order_failed: g('m_order_failed', 'count') || 0,
    p50: g('m_req_duration', 'med'), p99: g('m_req_duration', 'p(99)'),
    login_p50: g('m_login', 'med'), cart_p50: g('m_cart', 'med'), order_p50: g('m_order', 'med'), order_p99: g('m_order', 'p(99)'),
    browse_rate_target: BROWSE, browse_started: bStarted, browse_rate: BROWSE > 0 ? bStarted / MEASURE : 0,
    browse_dropped_win: BROWSE > 0 ? Math.max(0, Math.round(BROWSE * MEASURE - bStarted)) : 0,
    browse_p50: g('mb_duration', 'med'), browse_p99: g('mb_duration', 'p(99)'), browse_failed: g('mb_failed', 'count') || 0,
    browse_reqs: g('mb_reqs', 'count') || 0,   // 閲覧の計測窓内のリクエスト数 (1 周 = 2 リクエスト。browse_p50/p99 も 2 種類のリクエストを混ぜた値)
    // 時刻 (2026-11-07 追加、unix ミリ秒。OB の checkout.js と同じ)。k6 の計測窓 = k6_start_ms + WARMUP 秒 から MEASURE 秒
    k6_start_ms: (data.setup_data && data.setup_data.start) || null,
    k6_warmup_s: WARMUP,
    k6_summary_ms: Date.now(),
    close_every: CLOSE_EVERY,                         // 2026-12-23 追加 (OB・SN と同じく要約に残す)
    new_conns: g('m_newconn', 'count') || 0,          // 計測窓の中で新しく張った接続の数 (購入 + 閲覧)
  };
  return { stdout: '\n@@@K6_BEGIN@@@\n' + JSON.stringify(out) + '\n@@@K6_END@@@\n' };
}
