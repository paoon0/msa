#!/usr/bin/env python3
"""11/02 以降の実験ごとに、実験中に動いていたイメージの指紋 (digest) を Prometheus から引いて CSV に控える (2026-12-15 作成)。

ユーザ「11/2以降に行われた実験のイメージが同じものは、指紋をとっておいて」。読むだけ (Prometheus への問い合わせ)。
- 実験の時間帯: (a) *times*.csv の k6_start の最小〜最大 (OB・Sock Shop・SN)、(b) times 表の無い SN のフォルダは run.log の最初と最後の ISO 時刻。
  前後に 10 分の余白を足す。
- 問い合わせ: count by (image,image_id)(last_over_time(kube_pod_container_info{namespace=NS,image_id!=""}[窓])) を窓の終わりの時刻で 1 回。
  NS = exp (OB・Sock Shop) / sn-test (SN)。kube_pod_container_info は約 30 s おきの記録なので、窓の中に 1 回でも動いたコンテナは拾える。
- 判定: 同じ名前のイメージが窓の中で 1 種類の指紋だけなら「同一」、2 種類以上なら「混在」。
- Prometheus の記録は 2026-11-02 22:59 から (保存 180 日)。

使い方: python3 -I experiment_image_digests.py → image-digests-by-experiment.csv (BOM、同じフォルダ)
"""
import csv, glob, json, os, re, subprocess, collections, datetime

HOME = '/home/mizuki/ダウンロード'
OUT = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'image-digests-by-experiment.csv')
PAD = 600
T0 = datetime.datetime(2026, 11, 2, 22, 59).timestamp()

ip = subprocess.run(['kubectl', 'get', 'svc', '-n', 'monitoring', 'prometheus-grafana-kube-pr-prometheus',
                     '-o', 'jsonpath={.spec.clusterIP}'], capture_output=True, text=True, check=True).stdout.strip()
URL = f'http://{ip}:9090/api/v1/query'


def windows():
    pats = [HOME + '/msa/km2/experiments/**/*times*.csv', HOME + '/msa/sockshop/experiments/**/*times*.csv',
            HOME + '/DeathStarBench/rendered/**/*times*.csv']
    seen_dirs = set()
    for pat in pats:
        for p in glob.glob(pat, recursive=True):
            if p.endswith('-series.csv'):
                continue
            try:
                rows = list(csv.DictReader(open(p, encoding='utf-8-sig')))
            except Exception:
                continue
            ts = [float(r['k6_start']) for r in rows if r.get('k6_start')]
            ts = [t / 1000 if t > 1e12 else t for t in ts]
            if ts:
                ns = 'sn-test' if '/DeathStarBench/' in p else 'exp'
                seen_dirs.add(os.path.dirname(p))
                yield p, ns, min(ts), max(ts)
    # times 表の無い SN のフォルダ: run.log の ISO 時刻の最初と最後
    for log in glob.glob(HOME + '/DeathStarBench/rendered/**/run.log', recursive=True):
        d = os.path.dirname(log)
        if d in seen_dirs:
            continue
        iso = re.findall(r'20\d\d-\d\d-\d\dT\d\d:\d\d:\d\d[+-]\d\d:\d\d', open(log, encoding='utf-8', errors='replace').read())
        if iso:
            ts = [datetime.datetime.fromisoformat(x).timestamp() for x in iso]
            yield log, 'sn-test', min(ts), max(ts)


def query(ns, a, b):
    w = int(b - a + 2 * PAD)
    q = f'count by (image,image_id)(last_over_time(kube_pod_container_info{{namespace="{ns}",image_id!=""}}[{w}s]))'
    out = subprocess.run(['curl', '-s', '--max-time', '60', URL, '--data-urlencode', 'query=' + q,
                          '--data-urlencode', f'time={b + PAD:.0f}'], capture_output=True, text=True).stdout
    return [(r['metric']['image'], r['metric']['image_id'].split('@')[-1]) for r in json.loads(out)['data']['result']]


f = lambda t: datetime.datetime.fromtimestamp(t).isoformat(timespec='minutes')
rows = []
for p, ns, a, b in sorted(windows(), key=lambda x: x[2]):
    if b < T0:
        continue
    res = query(ns, a, b)
    n = collections.Counter(img for img, _ in res)
    for img, dig in sorted(res):
        rows.append([os.path.relpath(p, HOME), ns, f(a), f(b), img, dig, '同一' if n[img] == 1 else '混在',
                     '開始が Prometheus の記録より前' if a - PAD < T0 else ''])
with open(OUT, 'w', encoding='utf-8-sig', newline='') as fo:
    w = csv.writer(fo)
    w.writerow(['experiment_file (~/ダウンロード から)', 'namespace', 'k6_first', 'k6_last', 'image', 'digest', '判定', '注'])
    w.writerows(rows)
print('書き出した:', OUT, len(rows), '行')
print('混在:', sorted({(r[0], r[4]) for r in rows if r[6] == '混在'}))
