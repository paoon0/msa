#!/usr/bin/env python3
# 飽和の追加調査 (2026-12-04、ユーザ「飽和状態の計測についてもう少し調査を続けてほしい」)。新しい負荷は流していない。
# 1) 読みの応答に何件入るかの理論値: user-timeline は start=ri(0,100), stop=start+10 (mixed.js:37) で、
#    その人の投稿数 L から 1 回あたり min(10, max(0, L-start)) 件。home-timeline は全員 470 件以上 (redis zcard、P3 11 万件) なので常に 10 件。
#    20k 件は 1 人あたり Poisson(20401/962)、110k 件は実測分布 (posts-per-user-P3-110k.csv、user-timeline-mongodb の posts 配列長)。
# 2) 投稿 1 件の CPU が件数で変わるか: fill-cpu.csv (投稿だけ 400 回/s の最中の窓、cpuraw.py で生カウンタ差分) を並べる。
import csv, math, collections, os
os.chdir(os.path.dirname(os.path.abspath(__file__)))
f = lambda l: sum(max(0, min(10, l - s)) for s in range(101)) / 101 / 10
L = [int(r[0]) for r in csv.reader(open('posts-per-user-P3-110k.csv', encoding='utf-8-sig')) if r[0].isdigit()]
pois = lambda m: sum(math.exp(-m + k*math.log(m) - math.lgamma(k+1)) * f(k) for k in range(400))
u20, u110 = pois(20401/962), sum(map(f, L))/len(L)
print(f'U fill 20k={u20:.3f} 110k={u110:.4f}; H:U=2:1 の応答量 (飽和=1) 20k={(2+u20)/3:.3f} 110k={(2+u110)/3:.4f}')
print(f'110k: users={len(L)} min={min(L)} <110 件={sum(l<110 for l in L)} 人')
d = collections.defaultdict(dict); order = []
for w, c, n, m, dt in csv.reader(open('fill-cpu.csv', encoding='utf-8-sig')):
    if w == 'window' or c.startswith('k6'): continue
    d[c][w] = float(m); order.append(w) if w not in order else None
print('container,' + ','.join(order))
for c in sorted(d, key=lambda c: -d[c][order[0]]):
    print(c + ',' + ','.join('%.0f' % d[c].get(w, 0) for w in order))
print('TOTAL,' + ','.join('%.0f' % sum(d[c].get(w, 0) for c in d) for w in order))
