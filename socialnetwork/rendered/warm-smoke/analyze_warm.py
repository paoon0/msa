#!/usr/bin/env python3
# warm-smoke の解析 (2026-12-07)。慣らしの長さを決めるために、点の始まりから CPU が落ち着くまでの秒数を出す。
# 入力: cpu-raw.csv (全コンテナの CPU 累計カウンタの生サンプル)、steps.csv (各 k6 の開始・終了)、memseries.csv (memcached stats 15 秒ごと)
# CPU: Pod ごとに隣り合う 2 サンプルの差 ÷ 時間差 = その区間の平均 [m]。5 秒刻みの時刻でその値を引き、コンテナごとに Pod を合計。
#   スケール対象 = 13 サービス (DB・jaeger・k6 を除く)。
# 落ち着いた値 (定常) = 点の終わり 165 秒の平均 ([end−180, end−15])。P0 (10 分) も同じ。
# 落ち着くまでの秒数 = 点の開始から、30 秒移動平均が「その時刻以降ずっと」定常の ±X% に入る最初の時刻。X = 3 と 5。
# 出力: warm-series.csv (5 秒刻みの時系列)、warm-summary.csv (点ごと)、どちらも BOM 付き。標準出力に要約。
import csv, os, bisect, collections
here = os.path.dirname(os.path.abspath(__file__))
SCAL = ['nginx-thrift', 'compose-post-service', 'post-storage-service', 'user-timeline-service', 'home-timeline-service',
        'social-graph-service', 'text-service', 'unique-id-service', 'url-shorten-service', 'user-mention-service',
        'user-service', 'media-service', 'media-frontend']
SHOW = ['nginx-thrift', 'post-storage-service', 'user-timeline-service', 'compose-post-service', 'home-timeline-service', 'text-service']
isdb = lambda c: any(s in c for s in ('mongodb', 'redis', 'memcached'))
steps = list(csv.DictReader(open(os.path.join(here, 'steps.csv'), encoding='utf-8-sig')))
steps = [s for s in steps if not s['label'].startswith('fill')]
T0, T1 = int(steps[0]['start_unix']) - 60, int(steps[-1]['end_unix'])
# Pod ごとの区間平均
samp = collections.defaultdict(list)
for r in csv.DictReader(open(os.path.join(here, 'cpu-raw.csv'), encoding='utf-8-sig')):
    samp[(r['container'], r['pod'])].append((float(r['ts']), float(r['cpu_seconds'])))
seg = collections.defaultdict(list)   # container -> [(ta, tb, m)]
for (c, p), xs in samp.items():
    xs.sort()
    for (ta, va), (tb, vb) in zip(xs, xs[1:]):
        if tb > ta and vb >= va: seg[c].append((ta, tb, 1000 * (vb - va) / (tb - ta)))
def at(c, t):
    return sum(m for ta, tb, m in seg.get(c, []) if ta < t <= tb)
grid = list(range(T0, T1 + 1, 5))
groups = {'scalable': SCAL, 'db': sorted(c for c in seg if isdb(c))}
ser = {}
for t in grid:
    row = {c: at(c, t) for c in SCAL + groups['db']}
    row['scalable'] = sum(row[c] for c in SCAL); row['db'] = sum(row[c] for c in groups['db'])
    ser[t] = row
# memcached の当たり率 (15 秒ごとの差分)
mem = [r for r in csv.DictReader(open(os.path.join(here, 'memseries.csv'), encoding='utf-8-sig')) if r['label'].isdigit()]
hit = []
for a, b in zip(mem, mem[1:]):
    dh, dm = int(b['get_hits']) - int(a['get_hits']), int(b['get_misses']) - int(a['get_misses'])
    if dh + dm > 0: hit.append((int(b['label']), dh / (dh + dm), float(b['bytes_MB']), int(b['evictions'])))
def hit_at(t):
    i = bisect.bisect_left([h[0] for h in hit], t)
    return hit[i] if i < len(hit) else (None, None, None, None)
lab = lambda t: next((s['label'] for s in steps if int(s['start_unix']) <= t <= int(s['end_unix'])), '')
with open(os.path.join(here, 'warm-series.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
    w = csv.writer(fh); w.writerow(['t_unix', 'step', 'scalable_m', 'db_m'] + [c + '_m' for c in SHOW] + ['memcached_hit', 'memcached_MB'])
    for t in grid:
        h = hit_at(t)
        w.writerow([t, lab(t), round(ser[t]['scalable']), round(ser[t]['db'])] + [round(ser[t][c]) for c in SHOW] +
                   ['' if h[1] is None else round(h[1], 4), '' if h[2] is None else h[2]])
def settle(key, s, e, X):
    ref_ts = [t for t in grid if e - 180 <= t <= e - 15]
    ref = sum(ser[t][key] for t in ref_ts) / len(ref_ts)
    ts = [t for t in grid if s + 30 <= t <= e - 15]
    ma = {t: sum(ser[u][key] for u in grid if t - 30 < u <= t) / 6 for t in ts}
    if ref < 20: return ref, None   # 小さすぎるものは割合で見ない
    ok = None
    for t in reversed(ts):
        if abs(ma[t] - ref) <= X / 100 * ref: ok = t
        else: break
    return ref, (None if ok is None else ok - s)
out = []
for st in steps:
    if st['label'] == 'idle': continue
    s, e = int(st['start_unix']), int(st['end_unix'])
    for key in ['scalable', 'db'] + SHOW:
        ref, s3 = settle(key, s, e, 3); _, s5 = settle(key, s, e, 5)
        first = [ser[t][key] for t in grid if s + 15 <= t <= s + 60]
        out.append([st['label'], key, round(ref), s5, s3, round(sum(first) / len(first)) if first else ''])
with open(os.path.join(here, 'warm-summary.csv'), 'w', newline='', encoding='utf-8-sig') as fh:
    w = csv.writer(fh); w.writerow(['step', 'series', 'steady_m (end-180..end-15)', 'settle_s_5pct', 'settle_s_3pct', 'mean_m_first_15..60s'])
    w.writerows(out)
for r in out:
    if r[1] in ('scalable', 'db', 'nginx-thrift', 'post-storage-service'): print(r)
# 負荷なし 5 分: 前の点の影響が残るか
idle = next((s for s in steps if s['label'] == 'idle'), None)
if idle:
    s = int(idle['start_unix'])
    for a in (0, 30, 60, 120, 240):
        ts = [t for t in grid if s + a <= t < s + a + 30]
        if ts: print('idle +%ds' % a, 'scalable %.0f db %.0f' % (sum(ser[t]['scalable'] for t in ts) / len(ts), sum(ser[t]['db'] for t in ts) / len(ts)))
p0 = next(s for s in steps if s['label'].startswith('P0'))
print('P0 memcached hit (60 s ごと):', [(t - int(p0['start_unix']), round(h, 3), mb) for t, h, mb, ev in hit if int(p0['start_unix']) <= t <= int(p0['end_unix'])][::4])
