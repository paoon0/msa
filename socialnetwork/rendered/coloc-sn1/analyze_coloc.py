#!/usr/bin/env python3
"""coloc-sn1 の解析 (2026-12-14 作成)。run_coloc.sh が書いた results.csv から、PLAN.md §4 の予測と突き合わせる表を出す。

再計算するもの (2 組: nginx-thrift + compose-post-service、nginx-thrift + home-timeline-service。配合 U400C100 / U200C200 / U800C100):
  1. 配合 × アームの窓の時間平均台数 (nginx / 相手 / 同居 Pod)、最頻値、最小-最大 (サイクルごと)。
  2. 損 [m] = 同居 Pod の時間平均台数 × (nginx の枠 + 相手の枠) − (分離 nginx の時間平均台数 × nginx の枠 + 分離の相手の時間平均台数 × 相手の枠)
     枠: nginx 1367m、compose 97m、home-timeline 30m (PLAN.md §3, §2)。損 > 0 が同居の損、< 0 が得 (loss-counting-time-average と同じ式)。
     2 通りで出す: (a) 同じサイクルの sep で引く、(b) 全サイクルの sep の平均で引く (分離と同居は別の時間帯なので物差しは平均、という OB の決め方)。
     内訳: nginx の分 = 1367 × (同居 − 分離 nginx)、相手の分 = 相手の枠 × (同居 − 分離の相手)。プラスの側 = 引きずられた (余分に持たされた) 側。
  3. 引きずられた側 (最頻値で判定): 同居の最頻台数が 分離 nginx の最頻より多く 分離の相手の最頻と同じ → nginx が引きずられた、
     分離の相手より多く nginx と同じ → 相手が引きずられた、両方と同じ → なし、それ以外 → 「その他」。
     揺れた点の印: その点の台数の最小 ≠ 最大 (窓の中で台数が変わった) の点には * を付ける (判定は最頻値のまま。揺れた回は「議論の余地あり」)。
  4. 予測 (PLAN.md §4 の整数台数) との比較: 予測の損 [m] と 引きずられる側を表に並べ、観測 (最頻値判定・時間平均の損) を横に置く。
  5. コンテナ別 CPU [m] (窓の生カウンタ) のアーム別平均 (同居しても CPU は変わらないはず、の確認)。点の状態 (point_status が ok でない点) の一覧。
サンプル数が少ない (2 サイクル) ので検定はしない。n と最小-最大を必ず添える。標準ライブラリのみ。
使い方: python3 analyze_coloc.py [results.csv] > analysis-coloc.txt     (既定: 同じフォルダの run*/results.csv は探さない。引数で指定)
"""
import csv, sys, collections, statistics as st

SRC = sys.argv[1] if len(sys.argv) > 1 else 'results.csv'
RN = 1367
PARTNERS = {'compose': ('coloc-compose', 'compose', 97), 'htl': ('coloc-htl', 'htl', 30)}
# PLAN.md §4 の予測 (分離 nginx 台数, 分離 相手台数, 同居台数, 引きずられる側)
PRED = {
    'compose': {'U400C100': (3, 3, 3, 'なし'), 'U200C200': (2, 4, 4, 'nginx'), 'U800C100': (5, 3, 5, 'compose')},
    'htl': {'U400C100': (3, 3, 3, 'なし'), 'U200C200': (2, 4, 4, 'nginx'), 'U800C100': (5, 3, 5, 'htl')},
}
MIXES = ['U400C100', 'U200C200', 'U800C100']


def f(x):
    return float(x) if x not in ('', None) else None


rows = list(csv.DictReader(open(SRC, encoding='utf-8-sig', newline='')))
print(f'入力: {SRC}  点数 {len(rows)}')
by = {}
for r in rows:
    by.setdefault((int(r['cycle']), r['arm'], r['mix']), []).append(r)
dup = [k for k, v in by.items() if len(v) > 1]
if dup:
    print('注意: 同じ (cycle, arm, mix) が複数ある。最後の 1 行を使う:', dup)
P = {k: v[-1] for k, v in by.items()}
cycles = sorted({k[0] for k in P})
arms = sorted({k[1] for k in P})
print(f'サイクル {cycles}  アーム {arms}')


def msd(xs):
    xs = [x for x in xs if x is not None]
    if not xs:
        return None, None, 0
    return sum(xs) / len(xs), (st.stdev(xs) if len(xs) > 1 else None), len(xs)


def fmt(x, nd=2):
    return '-' if x is None else (f'{x:.{nd}f}' if isinstance(x, float) else str(x))


def tr(r, side):                # side: nginx / compose / htl / pod
    return f(r[f'{side}_tavg']), f(r[f'{side}_mode']), f(r[f'{side}_min']), f(r[f'{side}_max'])


print('\n=== 1. 台数 (窓の時間平均 / 最頻 / 最小-最大。* = 窓の中で台数が変わった) ===')
for mix in MIXES:
    for cyc in cycles:
        parts = []
        for arm in arms:
            r = P.get((cyc, arm, mix))
            if not r:
                parts.append(f'{arm}: (欠)')
                continue
            sides = ['nginx', 'compose', 'htl'] if arm == 'sep' else ['pod', 'htl' if arm == 'coloc-compose' else 'compose']
            s = []
            for sd in sides:
                t, m, lo, hi = tr(r, sd)
                s.append(f'{sd}={fmt(t)}/{fmt(m, 0)}/{fmt(lo, 0)}-{fmt(hi, 0)}{"*" if lo is not None and lo != hi else ""}')
            parts.append(f'{arm}: ' + ' '.join(s))
        print(f'{mix} cyc{cyc}  ' + ' | '.join(parts))

for key, (carm, other, req) in PARTNERS.items():
    print(f'\n=== 2〜4. 組 nginx-thrift + {other} (枠 {RN} + {req} = {RN + req} m)。同居アーム = {carm} ===')
    sep_by_mix = {mix: [P[(c, 'sep', mix)] for c in cycles if (c, 'sep', mix) in P] for mix in MIXES}
    for mix in MIXES:
        pn, pp, pc, pdrag = PRED[key][mix]
        ploss = pc * (RN + req) - (pn * RN + pp * req)
        print(f'--- {mix}  予測: 分離 nginx {pn}・{other} {pp}、同居 {pc} → 損 {ploss} m ({ploss / 1000:.2f} コア)、引きずられる側 = {pdrag}')
        sp = sep_by_mix[mix]
        if not sp:
            print('   分離の点が無い'); continue
        sn_all = [tr(r, 'nginx')[0] for r in sp]
        so_all = [tr(r, other)[0] for r in sp]
        mean_sn, sd_sn, n_sn = msd(sn_all)
        mean_so, sd_so, n_so = msd(so_all)
        print(f'   分離 (n={n_sn}サイクル): nginx 平均 {fmt(mean_sn)} (sd {fmt(sd_sn)}、各回 {[fmt(x) for x in sn_all]})  {other} 平均 {fmt(mean_so)} (sd {fmt(sd_so)}、各回 {[fmt(x) for x in so_all]})')
        loss_a, loss_b, drags = [], [], []
        for cyc in cycles:
            c = P.get((cyc, carm, mix)); s = P.get((cyc, 'sep', mix))
            if not c:
                continue
            ct, cm, clo, chi = tr(c, 'pod')
            if ct is None:
                print(f'   cyc{cyc}: 同居の台数が取れていない (point_status={c["point_status"]})'); continue
            la = None
            if s:
                snt, snm, snlo, snhi = tr(s, 'nginx'); sot, som, solo, sohi = tr(s, other)
                if snt is None or sot is None:     # 分離の台数が取れていない点 (落とさず印を付けて飛ばす)
                    la = None
                    drags.append('判定不能(分離の台数なし)')
                    part = ''
                else:
                    la = ct * (RN + req) - (snt * RN + sot * req)
                    loss_a.append(la)
                    # 引きずり判定 (最頻値。どれかが無い = 最頻が同数だった点は判定しない)
                    if None in (cm, snm, som):
                        d = '判定不能(最頻値なし=同数)'
                    elif cm == snm and cm == som:
                        d = 'なし'
                    elif cm > snm and cm == som:
                        d = 'nginx'
                    elif cm > som and cm == snm:
                        d = other
                    else:
                        d = 'その他'
                    wob = any(lo is not None and lo != hi for lo, hi in ((clo, chi), (snlo, snhi), (solo, sohi)))
                    drags.append(d + ('*' if wob else ''))
                    part = f'  内訳 nginx {RN * (ct - snt):+.0f} m / {other} {req * (ct - sot):+.0f} m'
            else:
                part = ''
            lb = None
            if mean_sn is not None and mean_so is not None:
                lb = ct * (RN + req) - (mean_sn * RN + mean_so * req)
                loss_b.append(lb)
            print(f'   cyc{cyc}: 同居 {fmt(ct)}/{fmt(cm, 0)}/{fmt(clo, 0)}-{fmt(chi, 0)}  損(同サイクルの分離で) {fmt(la, 0)} m  損(分離の平均で) {fmt(lb, 0)} m  引きずり(最頻値) {drags[-1] if s else "-"}{part}')
        ma, sa, na = msd(loss_a); mb, sb, nb = msd(loss_b)
        print(f'   まとめ: 損 (同サイクル) 平均 {fmt(ma, 0)} m (n={na}, sd {fmt(sa, 0)})  損 (分離の平均) 平均 {fmt(mb, 0)} m (n={nb}, sd {fmt(sb, 0)})  '
              f'予測 {ploss} m / 引きずり 観測 {drags} vs 予測 {pdrag}')

print('\n=== 5. コンテナ別 CPU [m] (窓の生カウンタ。アーム別・配合別の平均、n=サイクル数) ===')
for mix in MIXES:
    for arm in arms:
        rs = [P[(c, arm, mix)] for c in cycles if (c, arm, mix) in P]
        if not rs:
            continue
        cs = {k: msd([f(r[f'cpu_{k}_mc']) for r in rs]) for k in ('nginx', 'compose', 'htl')}
        print(f'{mix} {arm:14s} n={len(rs)}  ' + '  '.join(f'{k}={fmt(v[0], 1)} m' + (f' (sd {fmt(v[1], 1)})' if v[1] is not None else '') for k, v in cs.items()))

print('\n=== 点の状態 (ok でない点・取りこぼし・失敗) ===')
bad = 0
for k in sorted(P):
    r = P[k]
    flag = []
    if r['point_status'] != 'ok':
        flag.append(r['point_status'])
    for p in ('u', 'c'):
        if r[f'{p}_dropped_win'] not in ('', '0'):
            flag.append(f'{p}_dropped_win={r[f"{p}_dropped_win"]}')
    if flag:
        bad += 1
        print(f'cyc{k[0]} {k[1]} {k[2]}: ' + '; '.join(flag))
print(f'(該当 {bad} / {len(P)} 点。落とした点は 0 点: 全部使っている)')
