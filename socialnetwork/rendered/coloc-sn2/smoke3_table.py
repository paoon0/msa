#!/usr/bin/env python3
"""smoke3 の 30 点 (分離 5 + 同居 25) を表にする (2026-12-18)。台数・CPU は results.csv のまま (丸めは表示だけ)。
損 (m) = 同居 Pod の台数 × (2 サービスの枠の和) − Σ(分離の同じ配合の台数 × 枠)。台数は窓の時間平均。分離は 1 サイクルだけ。
出力: smoke3-summary.csv / smoke3-pairs.csv (BOM 付き UTF-8) と、標準出力に Markdown の表。"""
import csv, os
D = os.path.dirname(os.path.abspath(__file__))
rows = list(csv.DictReader(open(os.path.join(D, 'smoke3', 'results.csv'), encoding='utf-8-sig')))
MIX = ['U400C100', 'U800C0', 'U0C200', 'U200C200', 'U800C50']
ARM = ['sep', 'pA', 'pB', 'pC', 'pD', 'pE']
FR = {'nginx': 2050, 'compose': 146, 'utl': 249, 'pstore': 549, 'text': 87, 'uniqid': 12}
# 組: (ホスト側の列, ゲスト側の列)。同居 Pod の台数はホスト側の列に入る (吸収された側の列にも同じ Deployment の台数)
PAIRS = {'pA': [('nginx', 'utl'), ('compose', 'pstore')], 'pB': [('nginx', 'compose'), ('pstore', 'utl')],
         'pC': [('compose', 'utl')], 'pD': [('compose', 'text')], 'pE': [('compose', 'uniqid')]}
rows.sort(key=lambda r: (MIX.index(r['mix']), ARM.index(r['arm'])))
sep = {r['mix']: r for r in rows if r['arm'] == 'sep'}
f2 = lambda x: f'{float(x):.2f}' if x not in ('', None) else ''
f1 = lambda x: f'{float(x):.1f}' if x not in ('', None) else ''
S = ['nginx', 'compose', 'utl', 'pstore', 'text', 'uniqid']
head = ['配合', 'アーム'] + [f'{s} 台数' for s in S] + ['処理サービスの台数の合計', '予約 (窓平均, コア)', 'ノード CPU (s)', 'softirq (s)',
        'p50 U (ms)', 'p50 C (ms)', '取りこぼし U/C', '失敗率 U/C', '窓の中で変化', '冷却待ち (s)', '最高温度', 'localhost_ok', '状態']
out = []
for r in rows:
    tot = sum(float(x.split(':')[1]) for x in r['replicas_tavg_all'].split()) if r['replicas_tavg_all'] else ''
    out.append([r['mix'], r['arm']] + [f2(r[f'{s}_tavg']) for s in S] + [f2(tot), f2(r['reserved_avg_cores']), f1(r['node_cpu_sec']),
               f1(r['softirq_cpu_sec']), f1(r['u_p50']), f1(r['c_p50']), f"{r['u_dropped_win']}/{r['c_dropped_win']}",
               f"{r['u_failed_rate_win']}/{r['c_failed_rate_win']}", r['replicas_changed_in_window'], r['cool_wait_s'], r['temp_max_c'],
               r['localhost_ok'], r['point_status']])
ph = ['配合', 'アーム', '組', 'ホスト側 分離台数', 'ゲスト側 分離台数', '同居 Pod 台数', '分離の予約 (m)', '同居の予約 (m)', '損 (m)', '損 (台, 同居 Pod)']
pout = []
for r in rows:
    if r['arm'] == 'sep':
        continue
    s0 = sep[r['mix']]
    for h, g in PAIRS[r['arm']]:
        nh, ng, nc = float(s0[f'{h}_tavg']), float(s0[f'{g}_tavg']), float(r[f'{h}_tavg'])
        a = nh * FR[h] + ng * FR[g]
        b = nc * (FR[h] + FR[g])
        pout.append([r['mix'], r['arm'], f'{h}+{g}', f2(nh), f2(ng), f2(nc), f'{a:.0f}', f'{b:.0f}', f'{b - a:+.0f}',
                     f'{(b - a) / (FR[h] + FR[g]):+.2f}'])
for name, hd, body in (('smoke3-summary.csv', head, out), ('smoke3-pairs.csv', ph, pout)):
    with open(os.path.join(D, name), 'w', encoding='utf-8-sig', newline='') as f:
        w = csv.writer(f); w.writerow(hd); w.writerows(body)
    print(f'## {name}'); print('| ' + ' | '.join(hd) + ' |'); print('|' + '---|' * len(hd))
    for o in body: print('| ' + ' | '.join(o) + ' |')
    print()
