#!/usr/bin/env python3
"""SS の HPA 実証の配合の候補を、分離の予測台数・同居アームの予測の損・台数の境目からの距離で比べる (2026-12-24、配合を選ぶための試算)。
使い方: python3 predict_mix_ss.py b40v100 b0v200 b50v0 b30v200 b60v50
係数: analysis-rho-ss4b.txt「1台 全点 (主)」の c・β・ν (mix-cpu4b、周波数固定)。枠: 基準 b40v100 で D1 ÷ 1.5 (PLAN-ss-hpa1.md §4)。
予測台数 = max(1, ceil(D ÷ (0.7 × 枠)))、D = c + β·b + ν·v (1 台の直線の式)。
入れていないもの (= 試算の限界): 2 台以上で増える CPU (front-end +15〜23%)、HPA の許容幅 10%、1 台から増えていく途中の経路。
同居の損 = 同居 Pod の台数 (= アーム内の予測台数の最大) × Σ枠 − Σ(分離の予測台数 × 枠) [m] (コンテナ別の判定を仮定)。
境目: D ÷ (0.7 × 枠) の小数部が 0.1 以下か 0.9 以上 (1 を超えるものだけ) を「揺れやすい」と表示。
"""
import math, sys

F = {'front-end': (53.9, 18.945, 4.740), 'catalogue': (3.4, 0.834, 1.331), 'carts': (-6.4, 8.452, 0.104),
     'orders': (-0.5, 8.985, 0.021), 'user': (0.9, 6.904, 0.014), 'shipping': (-0.0, 1.308, 0.013),
     'queue-master': (1.4, 1.213, 0.005), 'payment': (0.2, 0.660, 0.001)}
R = {s: round((c + be * 40 + nu * 100) / 1.5) for s, (c, be, nu) in F.items()}   # 基準 b40v100、÷1.5
ARMS = {'①購入側6つ': ['carts', 'orders', 'payment', 'shipping', 'user', 'queue-master'], '②front-end+catalogue': ['front-end', 'catalogue'],
        '③front-end+user': ['front-end', 'user'], '④orders+user': ['orders', 'user'], '⑤orders+payment': ['orders', 'payment']}


def parse(m):
    b, _, v = m[1:].partition('v')
    return int(b), int(v or 0)


def x(s, b, v):
    c, be, nu = F[s]
    return max(0.0, c + be * b + nu * v) / (0.7 * R[s])


print('枠 [m]: ' + ' '.join(f'{s} {r}' for s, r in R.items()))
for m in sys.argv[1:]:
    b, v = parse(m)
    n = {s: max(1, math.ceil(x(s, b, v) - 1e-9)) for s in F}
    res = sum(n[s] * R[s] for s in F)
    loss = {a: sum((max(n[t] for t in ss) - n[s]) * R[s] for s in ss) for a, ss in ARMS.items()}
    edge = [f'{s}={x(s, b, v):.2f}' for s in F if x(s, b, v) > 1 and not 0.1 < x(s, b, v) % 1 < 0.9]
    print(f'{m}: 分離 ' + ' '.join(f'{s} {n[s]}' for s in F) + f' | 予約 {res / 1000:.1f} コア')
    print('   損 [m]: ' + ' '.join(f'{a} {l}' for a, l in loss.items()) + ' | 境目: ' + (', '.join(edge) or 'なし'))
