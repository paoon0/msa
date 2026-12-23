#!/usr/bin/env python3
"""coloc-sn2 本番の解析 (2026-12-18、事前登録 PREREG-main.md と一緒に起動前に固定。読むだけ)。
使い方: python3 analyze_main.py <OUT>   (OUT = 本番の出力フォルダ。results.csv・cpu-raw.csv を読む)
書くもの (OUT の中、BOM 付き UTF-8):
  main-sep-baseline.csv  分離: サービス × 配合の台数 (窓の時間平均) の平均・sd・回数、最頻値の分かれ方 (各回の最頻値の度数)
  main-pairs.csv         同居: 回 × 組 × 配合。同居 Pod の台数 (時間平均・最頻)、予測との一致、損 [台] (主)・損 [m] (参考)、区分
  main-pairs-summary.csv 組 × 配合: 有効回数、引きずり (最頻) の回数、予測どおりの回数、損 [台] の平均、議論の余地ありの回数
  main-cpu-weighted.csv  参考: コンテナ CPU [m] を Pod の在窓時間で重み付けして足したもの (点 × Deployment × コンテナ)
定義 (PREREG-main.md と同じ):
  サービスの「分離の台数」= 分離の全有効回の時間平均の台数の平均。「分離の最頻」= 各回の最頻値のうち最も多いもの。
  損 [台] = Σ_{組の 2 サービス} (同居 Pod の時間平均の台数 − 分離の台数)。損 [m] = 同じ和を各サービスの枠で重み付け
    (= 同居台数 × (枠の和) − Σ 分離台数 × 枠)。
  引きずりあり = 同居 Pod の最頻 > min(分離の最頻 2 つ)。予測どおり = 引きずりの有無が PRED と一致。
  議論の余地あり = 同居 Pod の最頻が同数 (mode_tie) か、組のサービスの台数が窓の中で変わった回。小さいサービス (組の外) の揺れは別に数えるだけ。
  除外 = 取りこぼし (窓) が目標 × 280 s の 1% 超 / 失敗率 (窓) 1% 超 / start_ok≠1 / frames_ok≠1 / Pending・FailedScheduling あり /
    restarted / 負荷のある経路の localhost 接続が 0 本。除外した回は main-pairs.csv に理由付きで残す。
"""
import csv, json, os, sys, collections, statistics as st

OUT = sys.argv[1]
D = os.path.dirname(os.path.abspath(__file__))
A = json.load(open(os.path.join(D, 'arms.json'), encoding='utf-8'))
DEP = {'nginx': 'nginx-thrift', 'compose': 'compose-post-service', 'utl': 'user-timeline-service', 'pstore': 'post-storage-service',
       'text': 'text-service', 'uniqid': 'unique-id-service'}
FR = {s: int(A['frames'][f'{d}/{d}'].rstrip('m')) for s, d in DEP.items()}
# 組: (ホスト, ゲスト, 経路の負荷 U/C)。同居 Pod の台数はホスト側の列に入る
PAIRS = {'pA': [('nginx', 'utl', 'U'), ('compose', 'pstore', 'C')], 'pB': [('nginx', 'compose', 'C'), ('utl', 'pstore', 'U')],
         'pC': [('compose', 'utl', 'C')], 'pD': [('compose', 'text', 'C')], 'pE': [('compose', 'uniqid', 'C')]}
MIX = ['U400C100', 'U800C0', 'U0C200', 'U200C200', 'U800C50']
# 事前予測: 引きずりあり (1) / なし (0)。PREREG-main.md §3 の表と同じ
DRAG = {('nginx', 'utl'): 0, ('utl', 'pstore'): 0, ('compose', 'text'): 0, ('compose', 'uniqid'): 0,
        ('compose', 'pstore'): 1, ('nginx', 'compose'): 1, ('compose', 'utl'): 1}
PRED = {(h, g, m): (0 if m == 'U400C100' else DRAG[(h, g)]) for ps in PAIRS.values() for h, g, _ in ps for m in MIX}

rows = list(csv.DictReader(open(os.path.join(OUT, 'results.csv'), encoding='utf-8-sig')))
fnum = lambda x: float(x) if x not in ('', None) else None


def excl(r):
    why = []
    for p in 'uc':
        t = fnum(r[f'{p}_target']) or 0
        if t > 0:
            if (fnum(r[f'{p}_dropped_win']) or 0) > 0.01 * t * 280:
                why.append(f'{p}_dropped')
            if (fnum(r[f'{p}_failed_rate_win']) or 0) > 0.01:
                why.append(f'{p}_failed')
    if r['start_ok'] != '1':
        why.append('start_ok')
    if r['frames_ok'] != '1':
        why.append('frames_ok')
    if r['pending_in_window'] not in ('', '0') or r['failedscheduling_events'] not in ('', '0'):
        why.append('pending')
    if 'restarted' in r['point_status']:
        why.append('restarted')
    return why


# ---- 分離の基準 ----
sep_t = collections.defaultdict(list)
sep_m = collections.defaultdict(list)
for r in rows:
    if r['phase'] != 'sep' or excl(r):
        continue
    for s in DEP:
        if r[f'{s}_tavg']:
            sep_t[(s, r['mix'])].append(float(r[f'{s}_tavg']))
        if r[f'{s}_mode']:
            sep_m[(s, r['mix'])].append(int(float(r[f'{s}_mode'])))
base = {}
with open(os.path.join(OUT, 'main-sep-baseline.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f)
    w.writerow(['service', 'mix', 'n', 'tavg_mean', 'tavg_sd', 'mode_of_modes', 'modes_count'])
    for m in MIX:
        for s in DEP:
            v, md = sep_t.get((s, m), []), sep_m.get((s, m), [])
            if not v:
                continue
            c = collections.Counter(md)
            mom = c.most_common(1)[0][0] if md else ''
            base[(s, m)] = (st.mean(v), mom)
            w.writerow([s, m, len(v), round(st.mean(v), 3), round(st.stdev(v), 3) if len(v) > 1 else '', mom,
                        ' '.join(f'{k}:{c[k]}' for k in sorted(c))])

# ---- 同居 ----
out = []
for r in rows:
    if r['phase'] != 'coloc':
        continue
    why = excl(r)
    conns = {}
    for x in r['localhost_conns'].split():
        h, g, _, n = x.rsplit(':', 3)
        conns[(h, g)] = int(n)
    for h, g, path in PAIRS[r['arm']]:
        m = r['mix']
        why_p = list(why)
        load = fnum(r['u_target' if path == 'U' else 'c_target']) or 0
        key = next((k for k in conns if {k[0], k[1]} == {DEP[h], DEP[g]}), None)
        if load > 0 and (key is None or conns[key] == 0):
            why_p.append('localhost_0')
        if (h, m) not in base or (g, m) not in base:
            why_p.append('no_sep_baseline')
            out.append([r['cycle'], r['arm'], m, f'{h}+{g}'] + [''] * 9 + ['除外', ';'.join(why_p)])
            continue
        ct, cm = fnum(r[f'{h}_tavg']), r[f'{h}_mode']
        (bh, mh), (bg, mg) = base[(h, m)], base[(g, m)]
        loss_r = (ct - bh) + (ct - bg)
        loss_m = (ct - bh) * FR[h] + (ct - bg) * FR[g]
        tie = cm == '' or 'mode_tie' in r['point_status'] and any(DEP[s] in r['point_status'] for s in (h, g))
        moved = any(DEP[s] in r['replicas_changed_in_window'].split() for s in (h, g))
        drag = '' if cm == '' else int(int(float(cm)) > min(mh, mg))
        pred = PRED[(h, g, m)]
        cat = '除外' if why_p else ('議論の余地あり' if tie or moved else '有効')
        out.append([r['cycle'], r['arm'], m, f'{h}+{g}', mh, mg, round(ct, 3), cm, drag, pred,
                    '' if drag == '' else int(drag == pred), round(loss_r, 3), round(loss_m, 1), cat, ';'.join(why_p)])
H = ['cycle', 'arm', 'mix', 'pair', 'sep_mode_host', 'sep_mode_guest', 'coloc_tavg', 'coloc_mode', 'drag', 'pred_drag', 'hit',
     'loss_replicas', 'loss_m', 'category', 'excluded_reason']
with open(os.path.join(OUT, 'main-pairs.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f); w.writerow(H); w.writerows(out)

summ = collections.defaultdict(list)
for o in out:
    summ[(o[1], o[3], o[2])].append(o)
with open(os.path.join(OUT, 'main-pairs-summary.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f)
    w.writerow(['arm', 'pair', 'mix', 'n_all', 'n_valid', 'n_debatable', 'n_excluded', 'pred_drag', 'n_drag_valid', 'n_hit_valid',
                'loss_replicas_mean_valid', 'loss_m_mean_valid'])
    for (arm, pair, m), L in sorted(summ.items(), key=lambda k: (k[0][0], k[0][1], MIX.index(k[0][2]))):
        v = [o for o in L if o[13] == '有効']
        w.writerow([arm, pair, m, len(L), len(v), sum(o[13] == '議論の余地あり' for o in L), sum(o[13] == '除外' for o in L),
                    L[0][9] if L[0][9] != '' else '', sum(o[8] == 1 for o in v), sum(o[10] == 1 for o in v),
                    round(st.mean(o[11] for o in v), 3) if v else '', round(st.mean(o[12] for o in v), 1) if v else ''])

# ---- 参考: 在窓時間で重み付けしたコンテナ CPU ----
win = {(r['phase'], r['cycle'], r['arm'], r['order'], r['mix']): (fnum(r['win_from']), fnum(r['win_to'])) for r in rows}
g = collections.defaultdict(list)
rp = os.path.join(OUT, 'cpu-raw.csv')
if os.path.exists(rp):
    for y in csv.DictReader(open(rp, encoding='utf-8-sig')):
        g[(y['phase'], y['cycle'], y['arm'], y['order'], y['mix'], y['deploy'], y['container'], y['pod'])].append(
            (float(y['t_unix']), float(y['cpu_seconds_total'])))
acc = collections.defaultdict(float)
for k, v in g.items():
    a, b = win.get(k[:5], (None, None))
    if a is None or b is None or len(v) < 2:
        continue
    v.sort()
    (ta, va), (tb, vb) = v[0], v[-1]
    if tb <= ta or any(y[1] < x[1] for x, y in zip(v, v[1:])):
        continue
    rate = (vb - va) / (tb - ta)
    s = a if ta - a <= 20 else ta          # 端から 20 s 以内の記録は窓の端からいたとみなす (記録は約 15 s おき)
    e = b if b - tb <= 20 else tb
    acc[k[:7]] += 1000 * rate * max(0.0, e - s) / (b - a)
with open(os.path.join(OUT, 'main-cpu-weighted.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f)
    w.writerow(['phase', 'cycle', 'arm', 'order', 'mix', 'deploy', 'container', 'cpu_mc_weighted'])
    for k in sorted(acc):
        w.writerow(list(k) + [round(acc[k], 1)])
print(f'同居 {len(out)} 行 (有効 {sum(o[13] == "有効" for o in out)} / 議論の余地あり {sum(o[13] == "議論の余地あり" for o in out)} / 除外 {sum(o[13] == "除外" for o in out)})、'
      f'予測どおり {sum(o[10] == 1 for o in out if o[13] == "有効")}/{sum(o[13] == "有効" for o in out)}、分離の基準 {len(base)} 組')
