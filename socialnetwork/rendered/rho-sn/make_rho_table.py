#!/usr/bin/env python3
"""rho-sn1 の一覧表 rho-table.csv を analysis-rho-sn.csv から作る (2026-12-15 作成。12/10 に手で作った表の作り方を後から再現したもの)。

入力: analysis-rho-sn.csv (analyze_rho_sn.py の出力)。1 台・2 台の rho・rho_lo・rho_hi (ブートストラップ 95% 区間) と g_beta_over_nu を使う。
H/U/C の○×はコードを読んで決めた呼び出し経路 (km2/approach/related_work.md §9.33、rho.js:77 → wrk2-api/user-timeline/read.lua など) を
ここに定数で書いている。ρ を出すのは U で呼ばれる 3 サービスだけ (U で呼ばれないものは β≈0 で ρ=ν/β が無意味)。

使い方: python3 -I make_rho_table.py [analysis-rho-sn.csv] [出力 csv]
"""
import csv, sys

D = '/home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn1'
SRC = sys.argv[1] if len(sys.argv) > 1 else D + '/analysis-rho-sn.csv'
OUT = sys.argv[2] if len(sys.argv) > 2 else D + '/rho-table.csv'

# サービス: (H = home-timeline 読み, U = user-timeline 読み, C = 投稿)。表の並び順もこの順
PATHS = [('nginx-thrift', 'o', 'o', 'o'), ('post-storage-service', 'o', 'o', 'o'), ('user-timeline-service', 'x', 'o', 'o'),
         ('home-timeline-service', 'o', 'x', 'o'), ('compose-post-service', 'x', 'x', 'o'), ('text-service', 'x', 'x', 'o'),
         ('user-mention-service', 'x', 'x', 'o'), ('url-shorten-service', 'x', 'x', 'o'), ('social-graph-service', 'x', 'x', 'o'),
         ('unique-id-service', 'x', 'x', 'o'), ('user-service', 'x', 'x', 'o'), ('media-service', 'x', 'x', 'o'),
         ('media-frontend', 'x', 'x', 'x')]

a = {(r['replicas'], r['service']): r for r in csv.DictReader(open(SRC, encoding='utf-8-sig'))}

def rho(rep, s):
    r = a[(rep, s)]
    return '%.3f [%.3f, %.3f]' % (float(r['rho']), float(r['rho_lo']), float(r['rho_hi']))

def g(rep, s):
    v = float(a[(rep, s)]['g_beta_over_nu'])
    return '-' if v != v else '%.4f' % v

with open(OUT, 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f)
    w.writerow(['service', 'H(home-timeline読み)', 'U(user-timeline読み)', 'C(投稿)', 'ρの対象', 'ρ 1台 [95%]', 'ρ 2台 [95%]', 'g=β/ν 1台', 'g=β/ν 2台'])
    for s, h, u, c in PATHS:
        if u == 'o':
            w.writerow([s, h, u, c, '対象', rho('1', s), rho('2', s), g('1', s), g('2', s)])
        elif c == 'o':
            w.writerow([s, h, u, c, '対象外 (U で呼ばれない)', '-', '-', g('1', s), g('2', s)])
        else:
            w.writerow([s, h, u, c, '対象外 (どの負荷でも呼ばれない)', '-', '-', '-', '-'])
print('書き出した:', OUT)
