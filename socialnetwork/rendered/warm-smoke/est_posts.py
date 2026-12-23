#!/usr/bin/env python3
# 投稿数の推移の見積もり (2026-12-07、ユーザ「投稿数の推移が、実験を通じてどう変化するかの見積もりの表も作っておいてほしい」)。
# 前提: 格子 = U {0,200,400,800} × C {0,25,50,100} から (0,0) を除いた 15 点。格子ごとに立て直して投稿 FILL 件から始める。
#   1 点で投稿が流れる秒数 = WARM + MEAS (既定 60 + 180 = 240 s、OB と同じ)。慣らし (PREWARM) は U だけで投稿 0 とする。
#   点はシャッフルするので、k 点目までの投稿数は順番で変わる → 最小 (C の小さい点から) / 平均 / 最大 (大きい点から) を出す。
#   DB メモリは state-smoke3 の states.csv (15 万〜36.5 万件) に直線を当てて外挿しない範囲で推定。
# 出力: posts-estimate-grid.csv (1 格子の中)、posts-estimate-run.csv (実験全体)、どちらも BOM 付き UTF-8。
# 使い方: python3 est_posts.py [WARM MEAS PREWARM_MIN CYCLES]
import sys, csv, os
WARM, MEAS = (int(sys.argv[1]), int(sys.argv[2])) if len(sys.argv) > 2 else (60, 180)
PREWARM = float(sys.argv[3]) if len(sys.argv) > 3 else 3.0       # 分 (スモークで決める。仮)
CYCLES = int(sys.argv[4]) if len(sys.argv) > 4 else 6
FILL, FILL_RATE, SETUP_MIN, GAP_S = 150000, 400, 2.0, 10       # 立て直し約 2 分 (state-smoke3 実測 1 分 46 秒)、点の間の Job 入れ替え約 10 s
here = os.path.dirname(os.path.abspath(__file__))
CS = tuple(int(x) for x in os.environ.get("C_LEVELS", "0,25,50,100").split(","))   # 2026-12-08: C の段を環境変数で変えられるように (c200 案 = 0,50,100,200)
pts = [(u, c) for u in (0, 200, 400, 800) for c in CS if (u, c) != (0, 0)]
inc = sorted(c * (WARM + MEAS) for u, c in pts)                 # 各点で増える投稿数
# DB メモリの直線 (投稿数 → Mi)
rows = [r for r in csv.DictReader(open(os.path.join(here, '../state-smoke3/states.csv'), encoding='utf-8-sig')) if r['posts'] and int(r['posts']) >= 150000]
def fit(col):
    xs = [int(r['posts']) for r in rows if r[col]]; ys = [float(r[col]) for r in rows if r[col]]
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
    b = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sum((x - mx) ** 2 for x in xs)
    return lambda p: my + b * (p - mx)
LIM = {'home_timeline_redis': 6144, 'post_storage_mongodb': 3072, 'user_timeline_mongodb': 3072}
f = {k: fit(k) for k in LIM}
SUF = os.environ.get('SUFFIX', '')
out = os.path.join(here, 'posts-estimate-grid%s.csv' % SUF)
with open(out, 'w', newline='', encoding='utf-8-sig') as fh:
    w = csv.writer(fh)
    w.writerow(['終えた点の数', '経過分 (立て直しから)', '投稿数_最小', '投稿数_平均', '投稿数_最大',
                'home-timeline-redis_Mi (最大時)', 'post-storage-mongodb_Mi (最大時)', 'user-timeline-mongodb_Mi (最大時)', 'メモリ枠に対する最大の割合'])
    t0 = SETUP_MIN + FILL / FILL_RATE / 60 + PREWARM
    for k in range(16):
        lo, hi = FILL + sum(inc[:k]), FILL + sum(inc[::-1][:k])
        mean = FILL + sum(inc) * k / 15
        mem = {c: f[c](hi) for c in LIM}
        w.writerow([k, round(t0 + k * (WARM + MEAS + GAP_S) / 60, 1), lo, round(mean), hi] + [round(mem[c]) for c in LIM] + ['%.0f%%' % (100 * max(mem[c] / LIM[c] for c in LIM))])
grid_min = SETUP_MIN + FILL / FILL_RATE / 60 + PREWARM + 15 * (WARM + MEAS + GAP_S) / 60
out2 = os.path.join(here, 'posts-estimate-run%s.csv' % SUF)
with open(out2, 'w', newline='', encoding='utf-8-sig') as fh:
    w = csv.writer(fh)
    w.writerow(['サイクル', '台数', '開始 (経過時間)', '終了 (経過時間)', '始めの投稿数', '終わりの投稿数', 'その格子で増える投稿数'])
    t = 0.0
    for c in range(1, CYCLES + 1):
        for rep in ((1, 2) if c % 2 else (2, 1)):
            hm = lambda m: '%d:%02d' % (m // 60, m % 60)
            w.writerow([c, rep, hm(t), hm(t + grid_min), FILL, FILL + sum(inc), sum(inc)]); t += grid_min
print(f'1 点 {WARM}+{MEAS} s、最初の慣らし {PREWARM} 分、1 格子 {grid_min:.1f} 分、{CYCLES} サイクル = {2 * CYCLES} 格子 = {t / 60:.1f} 時間')
print(f'1 格子で増える投稿 {sum(inc)} 件 → 終わり {FILL + sum(inc)} 件')
