# mix-cpu6 (周波数を固定しない) の ρ を mix-cpu5 (固定) と並べる (2026-12-01、ユーザ指示「ρの結果と枠の計算を行ってほしい」)。
# CPU は -raw.csv の生カウンタ差分 (rho_raw_mc4mc5.py と同じ作り方)。除外・区間は analyze_rho2 と同じ。
# mc5 は既存の analysis-rho5-work/mc5raw.csv をそのまま使う。
# 使い方 (rightsizing/ で): python3 rho_compare_mc5mc6.py analysis-rho6-work > analysis-rho6.txt
#   → analysis-rho6-work/mc6raw.csv を書き、ρ の比較と除外を表示
import csv, collections, sys, io, contextlib, os
ARGS = list(sys.argv); sys.argv = ['x', 'results-mix-cpu5.csv', 'results-mix-cpu5.csv']
src = open('analyze_rho2.py').read().split('SEED = 20261010')[0]
with contextlib.redirect_stdout(io.StringIO()): exec(src)
P = ARGS[1]; os.makedirs(P, exist_ok=True)

def rawD(base):
    g = collections.defaultdict(list)
    for y in csv.DictReader(open(base + '-raw.csv')):
        g[(y['cycle'], y['point'], y['replicas'], y['deploy'], y['container'], y['pod'])].append((float(y['t_unix']), float(y['cpu_seconds_total'])))
    D = collections.defaultdict(float); bad = []
    for k, v in g.items():
        v.sort()
        # 2026-12-23: 記録 2 つ未満・累計が減った (窓の中で再起動) Pod は使わず、件数と中身を stderr に出す (SN write_point.py と同じ確かめ)
        if len(v) < 2 or any(b[1] < a[1] for a, b in zip(v, v[1:])):
            bad.append(k); continue
        D[k[:5]] += 1000 * (v[-1][1] - v[0][1]) / (v[-1][0] - v[0][0])
    print(f'# 生の記録の確かめ ({base}-raw.csv): 壊れた系列 (記録 2 つ未満・累計が減った) {len(bad)} 件' + ''.join(f'\n#   {k}' for k in bad), file=sys.stderr)
    return D

D = rawD('results-mix-cpu6'); rows = list(csv.DictReader(open('results-mix-cpu6.csv')))
with open(P + '/mc6raw.csv', 'w', newline='') as f:
    w = csv.DictWriter(f, fieldnames=rows[0].keys()); w.writeheader()
    for r in rows:
        k = (r['cycle'], r['point'], r['replicas'], r['deploy'], r.get('container', ''))
        if k in D: r['usage_mc'] = '%.3f' % D[k]
        w.writerow(r)

SV = ['frontend', 'productcatalogservice', 'recommendationservice', 'currencyservice', 'cartservice', 'adservice',
      'checkoutservice', 'paymentservice', 'shippingservice', 'emailservice']
SAT = {(100.0, 150.0), (50.0, 300.0)}
print('== 除外 (mc6)'); B = load(P + '/mc6raw.csv', report=True)
with contextlib.redirect_stdout(io.StringIO()): A = load('analysis-rho5-work/mc5raw.csv')
for n in ['1', '2']:
    print(f'== {n} 台  ρ: mc5 固定 → mc6 固定しない [サイクルブートストラップ 95%]  (t 区間)   R² (mc6)' + ('   | 飽和 2 点を外した ρ' if n == '1' else ''))
    for s in SV:
        out = []
        for X, seed in ((A, 20261010), (B, 20261011)):
            rr = X[(s, n)]; p = params(rr)['rho']; bs = boot(rr, lambda q: params(q), seed)
            per = [params([x for x in rr if x[0] == c])['rho'] for c in sorted({x[0] for x in rr})]
            tl, th = tint(per); out.append((p, pct([b['rho'] for b in bs], .025), pct([b['rho'] for b in bs], .975), tl, th))
        rr = B[(s, n)]; q = params(rr); my = sum(d for *_, d in rr) / len(rr)
        r2 = 1 - sum((d - q['c'] - q['beta'] * b - q['nu'] * v) ** 2 for _, b, v, d in rr) / sum((d - my) ** 2 for *_, d in rr)
        extra = ''
        if n == '1':
            f = lambda X: params([x for x in X[(s, n)] if (x[1], x[2]) not in SAT])['rho']
            extra = f'   | {f(A):.4f}→{f(B):.4f} ({f(B)-f(A):+.4f})'
        a, b = out
        print(f'  {SHORT[s]:9} {a[0]:.4f} [{a[1]:.4f},{a[2]:.4f}] → {b[0]:.4f} [{b[1]:.4f},{b[2]:.4f}] ({b[3]:.4f},{b[4]:.4f})  差 {b[0]-a[0]:+.4f}  R² {r2:.4f}{extra}')
    for x, y in (('frontend', 'productcatalogservice'), ('frontend', 'recommendationservice'), ('productcatalogservice', 'recommendationservice')):
        r = []
        for X in (A, B):
            per = [params([q for q in X[(x, n)] if q[0] == c])['rho'] - params([q for q in X[(y, n)] if q[0] == c])['rho']
                   for c in sorted({q[0] for q in X[(x, n)]})]
            pe = params(X[(x, n)])['rho'] - params(X[(y, n)])['rho']; tl, th = tint(per); r.append((pe, tl, th, per))
        print(f'  {SHORT[x]}−{SHORT[y]}: mc5 {r[0][0]:+.4f} ({r[0][1]:+.4f},{r[0][2]:+.4f}) → mc6 {r[1][0]:+.4f} ({r[1][1]:+.4f},{r[1][2]:+.4f})  mc6 のサイクル別 ' + ' / '.join(f'{v:+.4f}' for v in r[1][3]))
    print(f'  β・ν [CPU ms/周] mc5 → mc6')
    for s in SV[:6]:
        p5, p6 = params(A[(s, n)]), params(B[(s, n)])
        print(f"  {SHORT[s]:9} β {p5['beta']:7.3f} → {p6['beta']:7.3f} ({p6['beta']/p5['beta']-1:+.1%})   ν {p5['nu']:7.3f} → {p6['nu']:7.3f} ({p6['nu']/p5['nu']-1:+.1%})   c {p5['c']:6.1f} → {p6['c']:6.1f}")
