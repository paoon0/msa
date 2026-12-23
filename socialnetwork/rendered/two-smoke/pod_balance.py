#!/usr/bin/env python3
# two-smoke の解析 (2026-12-08): 2 台にしたときの Pod 間の偏りと、1 台 (warm-smoke) との合計の比較。
# 窓 = 各点の [開始 +90, 開始 +345] s (6 分の点の後半。開始はスクリプトが k6 を起動した時刻)。窓の内側の生サンプルの最初と最後の差 ÷ 時刻差。
# 出力: pod-balance.csv (BOM)・標準出力。比 = 大きい Pod ÷ 小さい Pod。
import csv, os, collections
here = os.path.dirname(os.path.abspath(__file__))
SCAL = ['nginx-thrift', 'compose-post-service', 'post-storage-service', 'user-timeline-service', 'home-timeline-service',
        'social-graph-service', 'text-service', 'unique-id-service', 'url-shorten-service', 'user-mention-service',
        'user-service', 'media-service', 'media-frontend']
def load(d):
    st = {s['label']: (int(s['start_unix']), int(s['end_unix'])) for s in csv.DictReader(open(os.path.join(d, 'steps.csv'), encoding='utf-8-sig'))}
    smp = collections.defaultdict(list)
    for r in csv.DictReader(open(os.path.join(d, 'cpu-raw.csv'), encoding='utf-8-sig')):
        smp[(r['container'], r['pod'])].append((float(r['ts']), float(r['cpu_seconds'])))
    return st, smp
def win(smp, a, b):
    out = collections.defaultdict(dict)
    for (c, p), xs in smp.items():
        xs = sorted(x for x in xs if a <= x[0] <= b)
        if len(xs) >= 2 and xs[-1][1] >= xs[0][1]:
            out[c][p] = 1000 * (xs[-1][1] - xs[0][1]) / (xs[-1][0] - xs[0][0])
    return out
st2, s2 = load(here); st1, s1 = load(os.path.join(here, '../warm-smoke'))
rows = []
for pt in ['U800C100', 'C25', 'U400C50']:
    a, _ = st2[pt]; w2 = win(s2, a + 90, a + 345)
    w1 = None
    if pt in st1: a1, _ = st1[pt]; w1 = win(s1, a1 + 90, a1 + 345)
    for c in SCAL:
        pods = sorted(w2.get(c, {}).values(), reverse=True)
        tot = sum(pods); one = sum(w1[c].values()) if w1 and c in w1 else None
        ratio = (pods[0] / pods[1]) if len(pods) == 2 and pods[1] > 1 else None
        rows.append([pt, c, len(pods)] + [round(x) for x in pods] + [''] * (2 - len(pods)) +
                    [round(tot), '' if ratio is None else round(ratio, 2), '' if one is None else round(one), '' if not one else '%+.1f%%' % (100 * (tot / one - 1))])
    t2 = sum(sum(w2[c].values()) for c in SCAL if c in w2); t1 = sum(sum(w1[c].values()) for c in SCAL if w1 and c in w1) if w1 else None
    rows.append([pt, '合計(13)', '', '', '', round(t2), '', '' if t1 is None else round(t1), '' if not t1 else '%+.1f%%' % (100 * (t2 / t1 - 1))])
with open(os.path.join(here, 'pod-balance.csv'), 'w', newline='', encoding='utf-8-sig') as f:
    w = csv.writer(f); w.writerow(['point', 'container', 'pods', 'pod_a_m', 'pod_b_m', 'total_2rep_m', 'ratio_big_small', 'total_1rep_warm_m', 'diff_2rep_vs_1rep']); w.writerows(rows)
for r in rows:
    if r[5] and (isinstance(r[5], int) and r[5] >= 15 or r[1] == '合計(13)'): print(r)
