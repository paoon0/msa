#!/usr/bin/env python3
"""coloc-sn1 のマニフェストを、rho-sn の SN マニフェストから作る (2026-12-14。2 組目 home-timeline の追加で作り直し)。実験は走らせない。ファイルを作るだけ。

アームは 3 つ (PLAN.md §2): sep (nginx・compose・home-timeline 別々) / coloc-compose (nginx+compose 同居) / coloc-htl (nginx+home-timeline 同居)。
作るもの (すべてこのスクリプトと同じフォルダ):
  nginx-thrift-sep.yaml        nginx-thrift Deployment (requests.cpu 912m → 1367m。それ以外は元のまま)。sep アームで使う
  nginx-compose-coloc.yaml     nginx-thrift Deployment に compose-post-service のコンテナを足したもの (nginx 1367m + compose 97m)
  nginx-htl-coloc.yaml         nginx-thrift Deployment に home-timeline-service のコンテナを足したもの (nginx 1367m + home-timeline 30m)
                               足すコンテナは image・command・ports・resources・volumeMounts と volume を元の Deployment からそのまま移す。limits は元のまま
  compose-service-sep.yaml / compose-service-coloc.yaml   Service compose-post-service の selector (元の Pod / nginx-thrift の Pod)
  htl-service-sep.yaml / htl-service-coloc.yaml           Service home-timeline-service の selector (元の Pod / nginx-thrift の Pod)
  patch-compose-97m.json / patch-htl-30m.json   単独で動くときの requests.cpu (compose 40m → 97m、home-timeline 71m → 30m) の strategic merge patch
  hpa-sep.yaml / hpa-coloc-compose.yaml / hpa-coloc-htl.yaml   HPA (各アーム。すべて ContainerResource・目標 70%・min 1 / max 8)
HPA の behavior (様子見の窓) は OB pdist-k3 と同じ: 増設 30 s・減少 30 s
  (出所: km2/experiments/rightsizing/plan-pdist-k3.md の「HPA の窓: 増設窓 (SU) 30 s・減少窓 (SD) 30 s」、ドライバ km2/experiments/summer2026/bundle-vs-loss2.sh の make_hpa の形)。許容幅は既定 (0.1)。
元の Deployment の文面は rho-sn/sn-test-state3-nosave.yaml から正規表現で切り出し、文字列の置換だけで作る (YAML ライブラリは使わない)。
置換が 1 か所に当たらなければ止まる (黙って作らない)。

使い方: python3 make_manifests.py      (どこで実行してもよい。何度走らせても同じ結果)
"""
import re, os, sys

HERE = os.path.dirname(os.path.abspath(__file__))
SRC = '/home/mizuki/ダウンロード/DeathStarBench/rendered/rho-sn/sn-test-state3-nosave.yaml'
NGINX_REQ, COMPOSE_REQ, HTL_REQ = '1367m', '97m', '30m'      # PLAN.md §3 (基準配合 U400C100 で 3 台になる枠) と §2 (home-timeline 30m)

docs = re.split(r'(?m)^---\s*$', open(SRC, encoding='utf-8').read())


def find(kind, name):
    hit = [d for d in docs if re.search(r'(?m)^kind: ' + kind + r'\s*$', d) and re.search(r'(?m)^  name: ' + re.escape(name) + r'\s*$', d)]
    if len(hit) != 1:
        sys.exit(f'{kind}/{name} が {len(hit)} 個見つかった (1 個のはず)')
    return hit[0].strip('\n') + '\n'


def sub1(pat, rep, s, flags=0):
    out, n = re.subn(pat, rep, s, flags=flags)
    if n != 1:
        sys.exit(f'置換が {n} か所に当たった (1 か所のはず): {pat}')
    return out


def write(name, text):
    open(f'{HERE}/{name}', 'w', encoding='utf-8').write(text)


nginx = find('Deployment', 'nginx-thrift')
nginx_sep = sub1(r'cpu: 912m', f'cpu: {NGINX_REQ}', nginx)     # 本体コンテナの requests は 912m の 1 か所 (init の alpine は 100m)
write('nginx-thrift-sep.yaml',
      '# coloc-sn1 sep アーム用 nginx-thrift Deployment (make_manifests.py が rho-sn のマニフェストから生成)。\n'
      f'# 元との差は requests.cpu 912m → {NGINX_REQ} だけ。limits・replicas・Pod の中身は元のまま。\n' + nginx_sep)


def coloc(name, other, req, label):
    """nginx-thrift の Deployment に other (compose-post-service / home-timeline-service) のコンテナと volume を足す"""
    dep = find('Deployment', other)
    body = re.search(r'(?ms)^      containers:\n(?P<b>.*?)^      volumes:\n', dep).group('b')
    cur = re.findall(r'(?m)^            cpu: (\d+m)\s*$', body)
    body = sub1(r'(?m)^(          requests:\n            cpu: )\d+m', lambda m: m.group(1) + req, body)
    body = body.rstrip('\n') + '\n'
    vol = re.search(r'(?ms)^      volumes:\n(?P<v>.*?)^      hostname:', dep).group('v')
    t = sub1(r'cpu: 912m', f'cpu: {NGINX_REQ}', nginx)
    t = sub1(r'(?m)^(      initContainers:\n)', lambda m: body + m.group(1), t)
    t = sub1(r'(?m)^(      volumes:\n)', lambda m: m.group(1) + vol, t)
    write(name,
          f'# coloc-sn1 {label} アーム用: nginx-thrift の Pod に {other} のコンテナを足した Deployment (make_manifests.py が生成)。\n'
          f'# nginx コンテナ requests.cpu {NGINX_REQ}、{other} コンテナ requests.cpu {req}。limits は元のまま (12800m)。\n'
          f'# {other} のコンテナ定義 (image・command・ports・resources・volumeMounts) と volume ({other}-config) は元の Deployment からそのまま移した。\n'
          f'# Pod の hostname は nginx-thrift のまま ({other} 側の hostname は捨てる)。{other} Deployment は 0 台にする (run_coloc.sh が kubectl scale)。\n'
          '# 通信は localhost にしない (Service 経由のまま)。\n' + t)


coloc('nginx-compose-coloc.yaml', 'compose-post-service', COMPOSE_REQ, 'coloc-compose')
coloc('nginx-htl-coloc.yaml', 'home-timeline-service', HTL_REQ, 'coloc-htl')

# ---- Service: selector だけ違う ----
for svc, tag in (('compose-post-service', 'compose'), ('home-timeline-service', 'htl')):
    s = find('Service', svc)
    write(f'{tag}-service-sep.yaml', f'# coloc-sn1: Service {svc} は {svc} の Pod へ (元のまま)。\n' + s)
    s2 = sub1(r'(?m)^    service: ' + svc + r'\s*$', '    service: nginx-thrift', s)
    write(f'{tag}-service-coloc.yaml',
          f'# coloc-sn1 同居アーム: Service {svc} の selector を nginx-thrift の Pod (= 同居 Pod) に向ける。\n'
          '# ポートは元のまま 9090 → targetPort 9090 (同居 Pod の 9090 のコンテナ)。\n' + s2)

# ---- 単独で動くときの requests の patch (コンテナ名で合わせる strategic merge patch) ----
for fn, c, req in (('patch-compose-97m.json', 'compose-post-service', COMPOSE_REQ), ('patch-htl-30m.json', 'home-timeline-service', HTL_REQ)):
    write(fn, '{"spec":{"template":{"spec":{"containers":[{"name":"' + c + '","resources":{"requests":{"cpu":"' + req + '"}}}]}}}}\n')

# ---- HPA ----
BEH = '  behavior:\n    scaleUp:   {stabilizationWindowSeconds: 30}\n    scaleDown: {stabilizationWindowSeconds: 30}\n'


def hpa(dep, conts):
    s = ('apiVersion: autoscaling/v2\nkind: HorizontalPodAutoscaler\nmetadata:\n  name: ' + dep + '\nspec:\n'
         '  scaleTargetRef: {apiVersion: apps/v1, kind: Deployment, name: ' + dep + '}\n  minReplicas: 1\n  maxReplicas: 8\n' + BEH + '  metrics:\n')
    for c in conts:
        s += ('  - type: ContainerResource\n    containerResource:\n      name: cpu\n      container: ' + c +
              '\n      target: {type: Utilization, averageUtilization: 70}\n')
    return s


N, C, H = 'nginx-thrift', 'compose-post-service', 'home-timeline-service'
HEADER = ('# coloc-sn1 {arm} アームの HPA。コンテナ別 (ContainerResource) の CPU 利用率 70%、min 1 / max 8、behavior は 増設 30 s・減少 30 s (OB pdist-k3 と同じ。出所は make_manifests.py の冒頭)。\n'
          '# コンテナ名は rho-sn/sn-test-state3-nosave.yaml の実際の名前。{note}\n')
write('hpa-sep.yaml', HEADER.format(arm='sep', note='nginx・compose・home-timeline を別々の HPA 3 つで。') + '---\n'.join([hpa(N, [N]), hpa(C, [C]), hpa(H, [H])]))
write('hpa-coloc-compose.yaml', HEADER.format(arm='coloc-compose', note='同居 Pod (Deployment nginx-thrift) に 2 本 (大きい方で台数が決まる) + home-timeline 単独。') + '---\n'.join([hpa(N, [N, C]), hpa(H, [H])]))
write('hpa-coloc-htl.yaml', HEADER.format(arm='coloc-htl', note='同居 Pod (Deployment nginx-thrift) に 2 本 (大きい方で台数が決まる) + compose 単独。') + '---\n'.join([hpa(N, [N, H]), hpa(C, [C])]))
print('作成しました')
