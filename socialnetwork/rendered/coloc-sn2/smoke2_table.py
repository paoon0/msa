#!/usr/bin/env python3
"""smoke2b (分離) + smoke2c (同居) の 20 点を 1 つの表にする (2026-12-17、ユーザ「結果を表にして」)。値は results.csv のまま (丸めは表示だけ)。
出力: smoke2-summary.csv (BOM 付き UTF-8) と、標準出力に Markdown の表。"""
import csv, os
D = os.path.dirname(os.path.abspath(__file__))
rows = []
for sub in ('smoke2b', 'smoke2c'):
    rows += list(csv.DictReader(open(os.path.join(D, sub, 'results.csv'), encoding='utf-8-sig')))
MIX = ['U400C100', 'U800C50', 'U400C50', 'U400C200', 'U200C100']
ARM = ['sep', 'pA', 'pB', 'pC']
PAIRS = {'sep': '分離', 'pA': 'nginx+utl / compose+pstore', 'pB': 'nginx+compose / utl+pstore', 'pC': 'compose+utl'}
rows.sort(key=lambda r: (MIX.index(r['mix']), ARM.index(r['arm'])))
f1 = lambda x: f'{float(x):.1f}' if x not in ('', None) else ''
f2 = lambda x: f'{float(x):.2f}' if x not in ('', None) else ''
head = ['配合', 'アーム', '同居の組', 'nginx 台数', 'compose 台数', 'user-timeline 台数', 'post-storage 台数', '処理サービスの台数の合計',
        '予約 (窓平均, コア)', 'ノード CPU (s)', 'softirq (s)', 'p50 U (ms)', 'p50 C (ms)', '取りこぼし U/C', '失敗率 U/C', '状態']
out = []
for r in rows:
    tot = sum(float(x.split(':')[1]) for x in r['replicas_tavg_all'].split()) if r['replicas_tavg_all'] else ''
    out.append([r['mix'], r['arm'], PAIRS[r['arm']], f2(r['nginx_tavg']), f2(r['compose_tavg']), f2(r['utl_tavg']), f2(r['pstore_tavg']),
                f2(tot), f2(r['reserved_avg_cores']), f1(r['node_cpu_sec']), f1(r['softirq_cpu_sec']), f1(r['u_p50']), f1(r['c_p50']),
                f"{r['u_dropped_win']}/{r['c_dropped_win']}", f"{r['u_failed_rate_win']}/{r['c_failed_rate_win']}", r['point_status']])
with open(os.path.join(D, 'smoke2-summary.csv'), 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f); w.writerow(head); w.writerows(out)
print('| ' + ' | '.join(head) + ' |'); print('|' + '---|' * len(head))
for o in out: print('| ' + ' | '.join(o) + ' |')
