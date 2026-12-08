"""Демо 003: выгрузка заказчика (demo002d) → новый слой редактора + источник для «Вида сверху».
Запуск (из корня репозитория): python3 tools/topview/merge_export.py <выгрузка.geojson> . <источник для рендера.json>
Выход: demo/demo_003_layer.json — слой 001 без убранного + base (правки как исходное состояние редактора 003);
       источник для рендера — всё в метрах (здания с крышами, ограды, вода, деревья, дорожки, новые объекты):
       python3 tools/topview/render.py 0.1 <png> <источник> → tiles.py.
"""
import json, math, sys, collections
EXP, REPO, ROUT = sys.argv[1], sys.argv[2], sys.argv[3]
L = json.load(open(REPO + '/demo/demo_001_layer.json'))
D = json.load(open(REPO + '/data.json'))
X = json.load(open(EXP))
lat0, lng0 = L['center']; KX = 111320 * math.cos(math.radians(lat0)); KY = 111320
M = lambda c: [round((c[1] - lng0) * KX, 3), round((c[0] - lat0) * KY, 3)]

def to_edit(f):
    p = dict(f['properties']); e = {'id': p.pop('id'), 'kind': p.pop('kind'), 'op': p.pop('op', 'new'), 't': p.pop('t')}
    tg = p.pop('target', None)
    if tg: e['target'] = tg
    g = f.get('geometry')
    if g:
        if g['type'] == 'Point': e['geom'] = [[g['coordinates'][1], g['coordinates'][0]]]
        elif g['type'] == 'Polygon': e['geom'] = [[c[1], c[0]] for c in g['coordinates'][0][:-1]]
        elif g['type'] == 'LineString':
            c = g['coordinates']
            if p.get('closed') and len(c) > 2 and c[0] == c[-1]: c = c[:-1]
            e['geom'] = [[x[1], x[0]] for x in c]
    e['props'] = p
    return e

ed = [to_edit(f) for f in X['features']]
rem = {e['target']: e['props'].get('of') for e in ed if e['kind'] == 'remove'}
st = collections.Counter()
base = []
for e in ed:
    if e['kind'] == 'remove': continue
    if e.get('target') and e['target'] in rem: st['правка убранного — пропущена'] += 1; continue
    base.append(e)
gone = collections.defaultdict(list)
for t, of in rem.items(): gone[of].append(t)

lay = {k: L[k] for k in ('center', 'zooBoundary', 'species', 'zones')}
lay['note'] = ('Демо 003: слой редактора = топосъёмка (001) без убранного в выгрузке ' + EXP.split('/')[-1].split('-', 1)[-1] +
               ' + base: остальные правки этой выгрузки как исходное состояние (в список правок и выгрузку 003 попадает только то, что изменено после).')
lay['source'] = {'export': EXP.split('/')[-1].split('-', 1)[-1], 'exported': X['meta'].get('exported'), 'count': len(ed)}
lay['buildings'] = [b for b in L['buildings'] if b['id'] not in rem]
lay['fences'] = [b for b in L['fences'] if b['id'] not in rem]
lay['trees'] = [b for b in L['trees'] if b['id'] not in rem]
lay['water'] = [b for b in L['water'] if b['id'] not in rem]
lay['pathsGone'] = gone.get('path', [])
lay['base'] = base
json.dump(lay, open(REPO + '/demo/demo_003_layer.json', 'w'), ensure_ascii=False, separators=(',', ':'))

# ---------- источник для рендера (метры) ----------
by = {(e['kind'], e.get('target')): e for e in base if e.get('target')}
def cur(kind, o, key='g'):
    e = by.get((kind, o['id'])); return (e['geom'] if e and e.get('geom') else o[key]), (e['props'] if e else {})
R = {'center': L['center'], 'buildings': [], 'fences': [], 'water': [], 'trees': [], 'paths': [], 'extras': []}
for b in lay['buildings']:
    g, p = cur('building', b)
    if p.get('state') in ('demolished', 'notbuilding'): st['здание: снесено / не здание'] += 1; continue
    R['buildings'].append({'id': b['id'], 'g': [M(c) for c in g], 'mat': b['mat'], 'roof': p.get('roof'), 'open': p.get('state') == 'open'})
for f in lay['fences']:
    g, p = cur('fence', f); R['fences'].append({'g': [M(c) for c in g], 'type': p.get('type'), 'closed': bool(p.get('closed'))})
for w in lay['water']:
    g, p = cur('water', w); R['water'].append([M(c) for c in g])
for t in lay['trees']:
    e = by.get(('tree', t['id'])); c = e['geom'][0] if e and e.get('geom') else t['c']
    R['trees'].append(M(c) + [(e['props'].get('size') if e else None) or 'm'])
P0 = {p['id']: p for p in D['paths']}
for e in base:
    if e['kind'] == 'path' and e.get('target') and e.get('geom'):
        o = P0.get(e['target'])
        R['paths'].append({'target': e['target'], 'old': [M(c) for c in o['coords']] if o else None, 'new': [M(c) for c in e['geom']]})
for t in lay['pathsGone']:
    o = P0.get(t)
    if o: R['paths'].append({'target': t, 'old': [M(c) for c in o['coords']], 'new': None})
for e in base:
    if e.get('target') or not e.get('geom'): continue
    k, p, g = e['kind'], e['props'], [M(c) for c in e['geom']]
    if k == 'building': R['buildings'].append({'id': e['id'], 'g': g, 'mat': 'membrane', 'roof': p.get('roof'), 'open': p.get('state') == 'open'})
    elif k == 'fence': R['fences'].append({'g': g, 'type': p.get('type'), 'closed': bool(p.get('closed'))})
    elif k == 'water': R['water'].append(g)
    elif k == 'tree': R['trees'].append(g[0] + [p.get('size') or 'm'])
    elif k == 'path': R['paths'].append({'old': None, 'new': g})
    elif k in ('enclosure', 'lawn', 'flowerbed', 'plaza', 'canopy', 'gazebo', 'bridge'):
        x = dict(p); x.update({'kind': k, 'g': g}); R['extras'].append(x)
    else: st['не для рендера: ' + k] += 1
json.dump(R, open(ROUT, 'w'), ensure_ascii=False)
print('выгрузка', len(ed), '· убрано', len(rem), dict(collections.Counter(rem.values())))
print('слой: зданий', len(lay['buildings']), 'оград', len(lay['fences']), 'деревьев', len(lay['trees']), 'воды', len(lay['water']), 'base', len(base))
print('рендер:', {k: len(v) for k, v in R.items() if isinstance(v, list)}, collections.Counter(x['kind'] for x in R['extras']))
print(dict(st))
