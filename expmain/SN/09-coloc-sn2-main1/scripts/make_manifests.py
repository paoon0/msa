#!/usr/bin/env python3
"""coloc-sn2 のマニフェストを作る (2026-12-16)。ファイルを作るだけで、実験は動かさない。

決めたこと (ユーザ、2026-12-15〜16。記録は .claude/memory/sn-coloc-sn1.md):
  * 5 組: nginx+user-timeline / post-storage+user-timeline / compose+post-storage / compose+nginx / compose+user-timeline
  * アームは 3 つ (サービスが重ならない組を 1 アームに入れる。OB pdist-k3 の pairsP1b などと同じ形):
      pA = nginx+user-timeline  と compose+post-storage
      pB = nginx+compose        と user-timeline+post-storage
      pC = compose+user-timeline
  * 2026-12-17 ユーザ「compose + unique-idとcompose + textを加えよう」(投稿だけで動く = g≈0 どうしの「近い組」): 2 アームを足す
      pD = compose+text
      pE = compose+unique-id
  * 枠 (requests.cpu) = rho-sn1 の基準配合 U400C100・1 台の CPU の全サイクル平均 ÷ 1.0 (基準で 2 台・1 台あたり 50%)。
    DB・キャッシュ・jaeger 以外の処理サービス 13 個すべてに HPA を付ける (OB と同じ = redis 以外の全 Deployment)。
    例外: media-frontend は 1 台の CPU が 0.0m (今回の負荷で呼ばれない) なので式が使えず、マニフェストの値のまま (OB の ad を大きめに決め打ちしたのと同じ扱い)。
    DB・キャッシュ・jaeger は 1 台固定・HPA 無し・枠はマニフェストのまま (OB の redis-cart と同じ扱い)。limits は全部マニフェストのまま (12800m)。
  * 同居させた 2 つの間の呼び出しだけ localhost (127.0.0.1) にする。待ち受けがぶつかる側 (C++ サービスどうしは両方 9090) は、
    同居アームの中だけ 9091 で待ち受ける。その Service は外向き 9090 のまま targetPort 9091、selector を同居 Pod に向ける (OB pairsQ2 と同じ形)。
    他の呼び手・分離アームは変えない。
      - nginx → 相手: nginx の Lua (wrk2-api の read.lua / compose.lua) の宛先を "127.0.0.1", 9090 に書き換えたファイルを ConfigMap にして、
        同居アームの nginx コンテナにだけファイル 1 つ単位で重ねてマウントする (nginx 8080 と相手 9090 はぶつからない)。
      - C++ → C++: 呼ぶ側の service-config.json の相手の項目を addr 127.0.0.1 / port 9091 に、呼ばれる側の自分の項目の port を 9091 にした
        ConfigMap の写し (名前 <サービス>-c2<アーム (小文字)>。K8s の名前は小文字のみ — 2026-12-17 smoke2b で大文字の pA が拒否されて中止) を作り、同居 Deployment のコンテナにはその写しをマウントする。
  * 同居 Pod は呼ぶ側の Deployment (nginx-thrift / compose-post-service / user-timeline-service) の中に作る。吸収された側の Deployment は 0 台にする (駆動が scale)。
  * HPA: コンテナ別 (ContainerResource) CPU 70%、min 1 / max 12、増設 30 s・減少 30 s (OB pdist-k3 3 回目と同じ。max も OB と同じ 12)。
    同居 Pod の HPA は 2 コンテナ分の指標を持つ (大きい方で台数が決まる)。吸収された側には HPA を作らない。

作るもの (このフォルダ):
  frames.csv               枠の表 (元の平均・sd・n と枠)
  base-c2.yaml             SN 全体のマニフェスト (rho-sn/sn-test-state3-nosave.yaml の 13 処理サービスの requests.cpu だけを枠に替えたもの)。立て直しに使う
  sep-restore.yaml         分離に戻すための 4 つ (nginx-thrift・compose・user-timeline・post-storage) の Deployment・Service (base-c2 と同じ中身)
  arm-pA.yaml 〜 arm-pE.yaml   同居アームの差分 (同居 Deployment・ConfigMap の写し・Lua の ConfigMap・向け直した Service)
  hpa-sep.yaml / hpa-pA.yaml 〜 hpa-pE.yaml
  arms.json                駆動・点検が読むアームの定義 (吸収される Deployment、同居 Pod、localhost の宛先ポート、HPA の対象)
使い方: python3 -I make_manifests.py   (何度走らせても同じ結果)
"""
import os, sys, re, csv, json, copy, statistics as st
import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
R = '/home/mizuki/ダウンロード/DeathStarBench/rendered'
SRC = f'{R}/rho-sn/sn-test-state3-nosave.yaml'
RHO1 = f'{R}/rho-sn1/results.csv'
LUA = f'{R}/dsb-fork-0d49cb4d37/socialNetwork/nginx-web-server/lua-scripts/wrk2-api'   # nginx の init コンテナが写す元 (hostPath)
BASE_MIX, DIV = 'U400C100', 1.0
LOGIC = ['nginx-thrift', 'compose-post-service', 'home-timeline-service', 'media-frontend', 'media-service', 'post-storage-service',
         'social-graph-service', 'text-service', 'unique-id-service', 'url-shorten-service', 'user-mention-service', 'user-service',
         'user-timeline-service']
KEEP_MANIFEST = {'media-frontend'}          # 1 台の CPU が 0 なので式を使わない
N, CP, UT, PS = 'nginx-thrift', 'compose-post-service', 'user-timeline-service', 'post-storage-service'
TX, UI = 'text-service', 'unique-id-service'
ALT = 9091
# 組: (同居 Pod を置く Deployment = 呼ぶ側, 吸収される側, 呼び方)。呼び方 lua:<ファイル> = nginx の Lua、cpp = C++ の設定
ARMS = {
    'pA': [(N, UT, 'lua:user-timeline/read.lua'), (CP, PS, 'cpp')],
    'pB': [(N, CP, 'lua:post/compose.lua'), (UT, PS, 'cpp')],
    'pC': [(CP, UT, 'cpp')],
    'pD': [(CP, TX, 'cpp')],      # 2026-12-17 追加
    'pE': [(CP, UI, 'cpp')],      # 2026-12-17 追加
}
HPA_MIN, HPA_MAX, TARGET, SU, SD = 1, 12, 70, 30, 30


def die(msg):
    sys.exit('止める: ' + msg)


docs = [d for d in yaml.safe_load_all(open(SRC, encoding='utf-8')) if d]
obj = {(d['kind'], d['metadata']['name']): d for d in docs}
if len(obj) != len(docs):
    die('同じ種類・名前のオブジェクトが重複している')

# ---- 枠 ----
vals = {}
for r in csv.DictReader(open(RHO1, encoding='utf-8-sig')):
    if r['replicas'] == '1' and r['point'] == BASE_MIX and r['row_status'] == 'ok' and r['point_status'] == 'ok':
        vals.setdefault((r['deploy'], r['container']), []).append(float(r['usage_mc']))
frames, rows = {}, []
for dname in LOGIC:
    dep = obj[('Deployment', dname)]
    for c in dep['spec']['template']['spec']['containers']:
        v = vals.get((dname, c['name']))
        if not v:
            die(f'rho-sn1 に {dname}/{c["name"]} の基準配合・1 台の行が無い')
        cur = c['resources']['requests']['cpu']
        if dname in KEEP_MANIFEST:
            fr, how = cur, 'マニフェストのまま (1 台の CPU がほぼ 0 で式が使えない)'
        else:
            m = round(st.mean(v) / DIV)
            if m < 1:
                die(f'{dname} の枠が 1m 未満')
            fr, how = f'{m}m', f'rho-sn1 {BASE_MIX} 1 台の平均 ÷ {DIV} を整数に丸め'
        frames[(dname, c['name'])] = fr
        rows.append([dname, c['name'], round(st.mean(v), 1), round(st.stdev(v), 1), len(v), cur, fr, how])
with open(f'{HERE}/frames.csv', 'w', encoding='utf-8-sig', newline='') as f:
    w = csv.writer(f, lineterminator='\n')
    w.writerow(['deploy', 'container', 'base_1rep_mean_mc', 'sd_mc', 'n', 'manifest_request', 'frame_request', 'how'])
    w.writerows(rows)

# ---- base-c2: 枠だけ替えた全体 ----
for dname in LOGIC:
    for c in obj[('Deployment', dname)]['spec']['template']['spec']['containers']:
        c['resources']['requests']['cpu'] = frames[(dname, c['name'])]


def dump(name, items, head):
    with open(f'{HERE}/{name}', 'w', encoding='utf-8') as f:
        f.write(head)
        f.write(yaml.safe_dump_all(items, sort_keys=False, allow_unicode=True, width=1000))


dump('base-c2.yaml', docs, '# coloc-sn2 の SN 全体 (make_manifests.py が rho-sn/sn-test-state3-nosave.yaml から生成)。違いは 13 処理サービスの requests.cpu だけ (frames.csv)。\n')
dump('sep-restore.yaml', [obj[('Deployment', d)] for d in (N, CP, UT, PS, TX, UI)] + [obj[('Service', d)] for d in (CP, UT, PS, TX, UI)],
     '# coloc-sn2: 分離に戻すための 6 つの Deployment と 5 つの Service (2026-12-17 に pD・pE の text・unique-id を追加) (base-c2.yaml と同じ中身)。ConfigMap は元の名前のものを使う (写しは別名なので消さなくてよい)。\n')


def svc_config(name):
    return json.loads(obj[('ConfigMap', name)]['data']['service-config.json'])


def cm_copy(name, newname, cfg):
    cm = copy.deepcopy(obj[('ConfigMap', name)])
    cm['metadata'] = {'name': newname, 'labels': {'coloc-sn2': 'copy-of-' + name}}
    cm['data']['service-config.json'] = json.dumps(cfg, indent=2) + '\n'
    return cm


def patch_lua(rel, svc):
    src = open(f'{LUA}/{rel}', encoding='utf-8').read()
    pat = f'"{svc}" .. k8s_suffix, 9090'
    if src.count(pat) != 1:
        die(f'{rel} に「{pat}」が 1 か所ではない')
    return src.replace(pat, '"127.0.0.1", 9090')


def hpa(dname, conts):
    return {'apiVersion': 'autoscaling/v2', 'kind': 'HorizontalPodAutoscaler', 'metadata': {'name': dname},
            'spec': {'scaleTargetRef': {'apiVersion': 'apps/v1', 'kind': 'Deployment', 'name': dname},
                     'minReplicas': HPA_MIN, 'maxReplicas': HPA_MAX,
                     'behavior': {'scaleUp': {'stabilizationWindowSeconds': SU}, 'scaleDown': {'stabilizationWindowSeconds': SD}},
                     'metrics': [{'type': 'ContainerResource', 'containerResource': {'name': 'cpu', 'container': c,
                                  'target': {'type': 'Utilization', 'averageUtilization': TARGET}}} for c in conts]}}


HHEAD = (f'# coloc-sn2 {{arm}} の HPA (make_manifests.py が生成)。コンテナ別 CPU {TARGET}%、min {HPA_MIN} / max {HPA_MAX}、増設 {SU} s・減少 {SD} s (OB pdist-k3 3 回目と同じ)。\n'
         '# 対象 = 処理サービス 13 個のうち、吸収されて 0 台の Deployment 以外。同居 Pod は 2 コンテナ分の指標。\n')
conts_of = {d: [c['name'] for c in obj[('Deployment', d)]['spec']['template']['spec']['containers']] for d in LOGIC}
dump('hpa-sep.yaml', [hpa(d, conts_of[d]) for d in LOGIC], HHEAD.format(arm='sep'))
arms_json = {'sep': {'absorbed': [], 'pods': {}, 'localhost': [], 'hpa': {d: conts_of[d] for d in LOGIC}}}

for arm, pairs in ARMS.items():
    items, info = [], {'absorbed': [], 'pods': {}, 'localhost': [], 'hpa': {}}
    for host, guest, how in pairs:
        dep = copy.deepcopy(obj[('Deployment', host)])
        g = copy.deepcopy(obj[('Deployment', guest)])
        gc = g['spec']['template']['spec']['containers']
        if len(gc) != 1:
            die(f'{guest} のコンテナが 1 つではない')
        gc = gc[0]
        hspec = dep['spec']['template']['spec']
        gvols = g['spec']['template']['spec']['volumes']
        if how.startswith('lua:'):
            rel = how[4:]
            port = 9090
            cmname = f'nginx-lua-c2{arm.lower()}'
            items.append({'apiVersion': 'v1', 'kind': 'ConfigMap', 'metadata': {'name': cmname, 'labels': {'coloc-sn2': 'lua'}},
                          'data': {os.path.basename(rel): patch_lua(rel, guest)}})
            hc = [c for c in hspec['containers'] if c['name'] == N][0]
            hc['volumeMounts'].append({'name': 'lua-c2', 'mountPath': f'/usr/local/openresty/nginx/lua-scripts/wrk2-api/{rel}',
                                       'subPath': os.path.basename(rel)})
            hspec['volumes'].append({'name': 'lua-c2', 'configMap': {'name': cmname}})
        else:
            port = ALT
            # 呼ぶ側の設定の写し: 相手を 127.0.0.1:9091 に
            cfg = svc_config(host)
            if guest not in cfg:
                die(f'{host} の設定に {guest} の項目が無い')
            cfg[guest]['addr'], cfg[guest]['port'] = '127.0.0.1', ALT
            hname = f'{host}-c2{arm.lower()}'
            items.append(cm_copy(host, hname, cfg))
            vol = [v for v in hspec['volumes'] if v.get('configMap', {}).get('name') == host]
            if len(vol) != 1:
                die(f'{host} の ConfigMap の volume が 1 つではない')
            vol[0]['configMap']['name'] = hname
            # 呼ばれる側の設定の写し: 自分の port を 9091 に
            cfg2 = svc_config(guest)
            cfg2[guest]['port'] = ALT
            gname = f'{guest}-c2{arm.lower()}'
            items.append(cm_copy(guest, gname, cfg2))
            gvols = copy.deepcopy(gvols)
            gv = [v for v in gvols if v.get('configMap', {}).get('name') == guest]
            if len(gv) != 1:
                die(f'{guest} の ConfigMap の volume が 1 つではない')
            gv[0]['configMap']['name'] = gname
            gc['ports'] = [{'containerPort': ALT}]
        hspec['containers'].append(gc)
        names = {v['name'] for v in hspec['volumes']}
        for v in gvols:
            if v['name'] in names:
                die(f'volume 名 {v["name"]} が重なる')
            hspec['volumes'].append(v)
        dep['metadata'].setdefault('annotations', {})['coloc-sn2'] = f'{arm}: {host} の Pod に {guest} を同居 ({how})'
        items.append(dep)
        s = copy.deepcopy(obj[('Service', guest)])
        s['spec']['selector'] = {'service': host}
        s['spec']['ports'][0]['targetPort'] = port
        items.append(s)
        info['absorbed'].append(guest)
        info['pods'][host] = [c['name'] for c in hspec['containers']]
        info['localhost'].append({'host': host, 'guest': guest, 'port': port, 'via': how})
    for d in LOGIC:
        if d in info['absorbed']:
            continue
        info['hpa'][d] = info['pods'].get(d, conts_of[d])
    arms_json[arm] = info
    dump(f'arm-{arm}.yaml', items,
         f'# coloc-sn2 アーム {arm} (make_manifests.py が生成): ' + ' / '.join(f'{h} の Pod に {g} ({w})' for h, g, w in pairs) + '\n'
         '# 吸収された側の Deployment は駆動が 0 台にする。Service は外向き 9090 のまま targetPort と selector だけ変える。\n')
    dump(f'hpa-{arm}.yaml', [hpa(d, cs) for d, cs in info['hpa'].items()], HHEAD.format(arm=arm))

json.dump({'arms': arms_json, 'logic': LOGIC, 'frames': {f'{d}/{c}': v for (d, c), v in frames.items()}},
          open(f'{HERE}/arms.json', 'w', encoding='utf-8'), ensure_ascii=False, indent=1)
for r in rows:
    print('%-24s %-24s 平均 %7.1f m (sd %.1f, n=%d)  マニフェスト %-6s → 枠 %s' % tuple(r[:7]))
print('作成しました:', sorted(f for f in os.listdir(HERE) if f.endswith(('.yaml', '.json', '.csv'))))
