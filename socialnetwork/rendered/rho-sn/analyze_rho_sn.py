#!/usr/bin/env python3
"""SN の ρ 計測 (rho-sn1) の解析。PREREG.md (2026-12-08) の手順 = OB の analyze_rho2.py と同じ。

OB の analyze_rho2.py から変えたところ (PREREG「変えるのは軸名と対象だけ」の確認用):
  1. 軸名: buy/view → U/C (列 u_target/c_target、u_dropped_win/c_dropped_win、u_achieved/c_achieved)。
  2. 対象: SN のスケール対象 13 サービス。
  3. CSV は BOM 付きなので encoding='utf-8-sig' で読む。
  4. SN で足した除外 (PREREG): row_status が ok でない行を除外して件数を出す。
  5. β = 0 のとき ρ = nan にする (OB 版は 0 除算で止まる。media-frontend は β = ν = 0)。
  6. OB 専用の節 (10/07 との比較、b50v150 で正規化した P 比、buy の範囲の感度) は外した。範囲の感度は U/C の範囲に置き換えた。
事後に足したもの (2026-12-09 アヌビス点検 → ユーザ決定「1 いいけど / 2 やって / 3 了解」。計測後に決めたので事後と明記する):
  A. 定義域外の印: ① U だけの点 (C=0) で D が全行 1 m 未満 (= 読みの経路にない) または ② β のブートストラップ 95% 区間が 0 以下を含む。
  B. 補助表 g = β/ν (= 1/ρ) とその区間、g のサービス間比較 (全サービス)。
  C. media-frontend は β = ν = 0 (この負荷で一度も呼ばれない) なので ρ・g とも出さない。
PREREG の追加確認: user-timeline-service の残差と投稿数 (posts_before と posts_after の平均) の関係。

使い方: python3 analyze_rho_sn.py [results.csv] > analysis.txt
"""
import csv, collections, random, sys, math

SRC = sys.argv[1] if len(sys.argv) > 1 else '/home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn1/results.csv'
SVCS = ['nginx-thrift', 'post-storage-service', 'user-timeline-service', 'compose-post-service',
        'home-timeline-service', 'social-graph-service', 'text-service', 'unique-id-service', 'url-shorten-service',
        'user-mention-service', 'user-service', 'media-service', 'media-frontend']
SHORT = {'nginx-thrift': 'nginx', 'post-storage-service': 'poststore', 'user-timeline-service': 'utl',
         'compose-post-service': 'compose', 'home-timeline-service': 'htl', 'social-graph-service': 'sgraph',
         'text-service': 'text', 'unique-id-service': 'uniqid', 'url-shorten-service': 'url',
         'user-mention-service': 'mention', 'user-service': 'user', 'media-service': 'media',
         'media-frontend': 'mediafe'}
NB = 2000
SEED = 20261010
T975 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365}


def solve(A, B):
    k = len(B); M = [A[i][:] + [B[i]] for i in range(k)]
    for i in range(k):
        p = max(range(i, k), key=lambda r: abs(M[r][i])); M[i], M[p] = M[p], M[i]
        for r in range(k):
            if r != i:
                f = M[r][i] / M[i][i]; M[r] = [M[r][j] - f * M[i][j] for j in range(k + 1)]
    return [M[i][k] / M[i][i] for i in range(k)]


def ols(rows, inter=False):
    """rows = [(U, C, D)] → [c, β, ν(, γ)]"""
    X = [(1.0, u, c, u * c) if inter else (1.0, u, c) for u, c, _ in rows]
    y = [d for *_, d in rows]; k = len(X[0])
    A = [[sum(x[i] * x[j] for x in X) for j in range(k)] for i in range(k)]
    B = [sum(x[i] * yy for x, yy in zip(X, y)) for i in range(k)]
    return solve(A, B)


def div(a, b):
    return a / b if b != 0 else float('nan')


def load(path):
    data = collections.defaultdict(list)   # (svc, n) -> [(cycle, U, C, D, posts, order)]
    excl_pt, excl_svc, nosum, badrow = set(), [], set(), []
    rows = list(csv.DictReader(open(path, encoding='utf-8-sig')))
    for r in rows:
        key = (r['cycle'], r['point'], r['replicas'])
        u, c = float(r['u_target']), float(r['c_target'])
        if r['u_achieved'] == '' and u > 0 or r['c_achieved'] == '' and c > 0 or r['point_status'] != 'ok':
            nosum.add(key); continue
        if float(r['u_dropped_win'] or 0) > 0.01 * u * 180 or float(r['c_dropped_win'] or 0) > 0.01 * c * 180:
            excl_pt.add(key)
    agg = collections.defaultdict(float); meta = {}
    for r in rows:
        key = (r['cycle'], r['point'], r['replicas'])
        if r['deploy'] not in SVCS or key in excl_pt or key in nosum:
            continue
        if r['row_status'] != 'ok':
            badrow.append((key, r['deploy'])); continue
        if float(r['throttle_pct'] or 0) > 5:
            excl_svc.append((key, r['deploy'])); continue
        agg[(r['deploy'], key)] += float(r['usage_mc'])
        meta[key] = (float(r['u_target']), float(r['c_target']),
                     (float(r['posts_before']) + float(r['posts_after'])) / 2, int(r['order']))
    for (s, key), d in agg.items():
        u, c, posts, order = meta[key]
        data[(s, key[2])].append((int(key[0]), u, c, d, posts, order))
    print(f'除外: 取りこぼし超過の点 {len(excl_pt)} 件 {sorted(excl_pt)}')
    print(f'      summary 未回収・status が ok でない点 {len(nosum)} 件 {sorted(nosum)}')
    print(f'      row_status が ok でない行 {len(badrow)} 件 {badrow[:10]}')
    print(f'      絞り > 5% のサービス {len(excl_svc)} 件 {excl_svc[:10]}')
    return data


def params(rows, sel=lambda u, c: True, inter=False):
    p = ols([(u, c, d) for _, u, c, d, *_ in rows if sel(u, c)], inter)
    c0, be, nu = p[:3]
    out = {'c': c0, 'beta': be, 'nu': nu, 'rho': div(nu, be), 'g': div(be, nu), 'a': div(c0, be)}
    if inter:
        out['gamma'] = p[3]
    return out


def boot(rows, fn, seed):
    cyc = sorted({x[0] for x in rows}); rnd = random.Random(seed); out = []
    by = {c: [x for x in rows if x[0] == c] for c in cyc}
    for _ in range(NB):
        pick = [rnd.choice(cyc) for _ in cyc]
        out.append(fn([x for c in pick for x in by[c]]))
    return out


def pct(xs, q):
    xs = sorted(x for x in xs if not math.isnan(x))
    if not xs:
        return float('nan')
    i = q * (len(xs) - 1); lo = int(math.floor(i)); hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (i - lo)


def tint(vals):
    vals = [v for v in vals if not math.isnan(v)]
    n = len(vals)
    if n < 2:
        return float('nan'), float('nan')
    m = sum(vals) / n; sd = (sum((x - m) ** 2 for x in vals) / (n - 1)) ** 0.5
    h = T975.get(n - 1, 2.0) * sd / n ** 0.5
    return m - h, m + h


data = load(SRC)
summary = []   # 結果の CSV (BOM 付き)
for n in ['1', '2']:
    print(f'\n==================== {n} 台固定 ====================')
    print('§主推定 (PREREG。全 15 点 × 有効サイクル)。[ ] = サイクルブートストラップ 95%、( ) = サイクル別の t 区間')
    print('  印 (事後): 経路外 = U だけの点で D が全行 1 m 未満 / β≤0 = β の 95% 区間が 0 以下を含む → ρ は定義域外 (参考に数値は出す)')
    print(f'{"svc":9} {"行":>4} {"c[m]":>7} {"β":>8} {"ν":>7} {"ρ=ν/β":>9} {"ρ boot95":>21} {"ρ t95":>21} {"印":<10}')
    boots, flag = {}, {}
    for s in SVCS:
        rows = data[(s, n)]
        p = params(rows)
        bs = boot(rows, params, SEED); boots[s] = bs
        uonly = [d for _, u, c, d, *_ in rows if c == 0]
        off = max(uonly) < 1.0
        bl, bh = pct([b['beta'] for b in bs], .025), pct([b['beta'] for b in bs], .975)
        f = '経路外' if off else ('β≤0' if bl <= 0 else '')
        if p['beta'] == 0 and p['nu'] == 0:
            f = '呼ばれない'
        flag[s] = f
        per = [params([x for x in rows if x[0] == c])['rho'] for c in sorted({x[0] for x in rows})]
        tl, th = tint(per)
        rl, rh = pct([b['rho'] for b in bs], .025), pct([b['rho'] for b in bs], .975)
        gl, gh = pct([b['g'] for b in bs], .025), pct([b['g'] for b in bs], .975)
        print(f'{SHORT[s]:9} {len(rows):4} {p["c"]:7.1f} {p["beta"]:8.4f} {p["nu"]:7.3f} {p["rho"]:9.3f} '
              f'[{rl:9.3f},{rh:9.3f}] ({tl:9.3f},{th:9.3f}) {f:<10}')
        summary.append([n, s, len(rows), p['c'], p['beta'], bl, bh, p['nu'], p['rho'], rl, rh, tl, th, p['g'], gl, gh, f])

    print('\n§補助表 (事後): g = β/ν (= 1/ρ)。0 に近いほど「投稿だけで動く」、大きいほど読みに寄る。[ ] = 同じブートストラップ')
    print(f'{"svc":9} {"g=β/ν":>9} {"g boot95":>21}  印')
    for s in SVCS:
        if flag[s] == '呼ばれない':
            print(f'{SHORT[s]:9} {"-":>9} {"-":>21}  呼ばれない (β=ν=0、ρ・g とも出さない)'); continue
        g = params(data[(s, n)])['g']; bs = boots[s]
        print(f'{SHORT[s]:9} {g:9.4f} [{pct([b["g"] for b in bs], .025):9.4f},{pct([b["g"] for b in bs], .975):9.4f}]  {flag[s]}')

    ok = [s for s in SVCS if flag[s] == '']
    print(f'\n§サービス間の差 ρ_s − ρ_t (印なしのサービスだけ: {", ".join(SHORT[s] for s in ok)})。* = 95% 区間が 0 を含まない')
    for i, s in enumerate(ok):
        for t in ok[i + 1:]:
            d = [a['rho'] - b['rho'] for a, b in zip(boots[s], boots[t])]
            pe = params(data[(s, n)])['rho'] - params(data[(t, n)])['rho']
            lo, hi = pct(d, .025), pct(d, .975)
            print(f'  {SHORT[s]:>9} − {SHORT[t]:<9} {pe:+7.3f} [{lo:+7.3f},{hi:+7.3f}] {"*" if lo > 0 or hi < 0 else ""}')

    gs = [s for s in SVCS if flag[s] != '呼ばれない']
    print(f'\n§補助 (事後): g_s − g_t (全 {len(gs)} サービス、{len(gs)*(len(gs)-1)//2} 組)。* = 95% 区間が 0 を含まない。多重比較の補正なし')
    for i, s in enumerate(gs):
        for t in gs[i + 1:]:
            d = [a['g'] - b['g'] for a, b in zip(boots[s], boots[t])]
            pe = params(data[(s, n)])['g'] - params(data[(t, n)])['g']
            lo, hi = pct(d, .025), pct(d, .975)
            print(f'  {SHORT[s]:>9} − {SHORT[t]:<9} {pe:+8.4f} [{lo:+8.4f},{hi:+8.4f}] {"*" if lo > 0 or hi < 0 else ""}')

    print('\n§感度 (参考): 当てはめる範囲・交互作用。γ [m/(回/s)^2]')
    print(f'{"svc":9} {"全点":>7} {"U≤400,C≤100":>12} {"U>0,C>0":>8} | {"交互:ρ":>7} {"γ×1e3":>7} {"γ boot95":>17}')
    for s in ok:
        rows = data[(s, n)]
        r0 = params(rows)['rho']; r1 = params(rows, lambda u, c: u <= 400 and c <= 100)['rho']
        r2 = params(rows, lambda u, c: u > 0 and c > 0)['rho']
        pi = params(rows, inter=True)
        gb = boot(rows, lambda rr: params(rr, inter=True)['gamma'], SEED)
        print(f'{SHORT[s]:9} {r0:7.3f} {r1:12.3f} {r2:8.3f} | {pi["rho"]:7.3f} {pi["gamma"]*1e3:7.3f} '
              f'[{pct(gb,.025)*1e3:7.3f},{pct(gb,.975)*1e3:7.3f}]')

    print('\n§PREREG の追加確認: user-timeline-service の残差 (実測 − 主推定) と投稿数')
    rows = data[('user-timeline-service', n)]; p = params(rows)
    res = [(posts, d - (p['c'] + p['beta'] * u + p['nu'] * c)) for _, u, c, d, posts, _ in rows]
    mx = sum(x for x, _ in res) / len(res); my = sum(y for _, y in res) / len(res)
    sxy = sum((x - mx) * (y - my) for x, y in res); sxx = sum((x - mx) ** 2 for x, _ in res)
    syy = sum((y - my) ** 2 for _, y in res)
    print(f'  行 {len(res)}、投稿数 {min(x for x,_ in res):.0f}〜{max(x for x,_ in res):.0f} 件、'
          f'傾き {sxy/sxx*1e4:+.3f} m / 1 万件、相関 r = {sxy/(sxx*syy)**0.5:+.3f}')

out = SRC.rsplit('/', 1)[0] + '/analysis-rho-sn.csv'
with open(out, 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f)
    w.writerow(['replicas', 'service', 'rows', 'c_m', 'beta', 'beta_lo', 'beta_hi', 'nu', 'rho', 'rho_lo', 'rho_hi',
                'rho_t_lo', 'rho_t_hi', 'g_beta_over_nu', 'g_lo', 'g_hi', 'flag_posthoc'])
    for r in summary:
        w.writerow([f'{x:.6g}' if isinstance(x, float) else x for x in r])
print(f'\n表を書き出した: {out}')
