"""Топосъёмка 2019 (PDF) → плитки для редактора (демо 003).
Без коммуникаций (водопровод, газ, канализация, связь, ЛЭП, теплотрасса) и без высотных отметок, сетки и служебных слоёв.
Привязка: аффинное преобразование PDF → метры от центра зоопарка (подгонка оград PDF к SVG-слоям, медиана 4 см).
Снесённое сооружение (слой «99 Снесено» SVG) — вырезается.
Запуск: python3 tools/topview/topo_tiles.py <PDF топосъёмки> <zoo-topo-2019-layers.svg> tools/topview/src/topo-pdf-georef.json demo/topo003 [zmin zmax]
PDF и SVG в репозиторий не входят (PDF — у заказчика; SVG — выдан заказчику 12.11.2026).
"""
import sys, json, math, re, os, shutil, numpy as np
import pymupdf as fitz
from PIL import Image
from scipy import ndimage
from matplotlib.path import Path as MPath
from shapely.geometry import MultiPoint

PDF, SVG, GEO, OUT = sys.argv[1:5]
Z0, Z1 = (int(sys.argv[5]), int(sys.argv[6])) if len(sys.argv) > 6 else (16, 21)
TS = 256
lat0, lng0 = 43.26391, 76.97632
KX = 111320 * math.cos(math.radians(lat0)); KY = 111320
BOUNDS = [[43.2604268, 76.9734241], [43.2671302, 76.9800343]]
A = np.array(json.load(open(GEO))['A']); A2 = A[:, :2]; a0 = A[:, 2]; Ai = np.linalg.inv(A2)
S_PT = math.sqrt(abs(np.linalg.det(A2)))           # метров в пункте PDF

def m2pt(X, Y):
    q = Ai @ (np.stack([X.ravel() - a0[0], Y.ravel() - a0[1]]))
    return q[0].reshape(X.shape), (-q[1]).reshape(X.shape)

# снесённое: оболочка путей слоя «99» SVG, метры
s = open(SVG, encoding='utf-8').read(); i = s.find('<g id="99'); g = s[i:s.find('</g>', i)]
pts = []
for d in re.findall(r' d="([^"]*)"', g):
    n = list(map(float, re.findall(r'-?[\d.]+', d))); pts += list(zip(n[0::2], n[1::2]))
DEM = None
if pts:
    P = np.array(pts); P = np.c_[(P[:, 0] - 640) / 2, -(P[:, 1] - 715.3) / 2]
    hull = MultiPoint([tuple(p) for p in P]).convex_hull.buffer(0.25)
    DEM = MPath(np.array(hull.exterior.coords)); print('снесено: оболочка %.0f м²' % hull.area)

doc = fitz.open(PDF)
OFF = re.compile('ВОДОПРО|ГАЗОПРО|КАНАЛИЗ|ЛИН_СВЯ|ЛЭП|ТЕПЛОТР|^PI_OT|^отм|^_points|^_Z_|^SETKR|^номера|^мрп|^Вспомог')
for x in doc.layer_ui_configs():
    if OFF.search(x['text']): doc.set_layer_ui_config(x['number'], action=2)
page = doc[0]

def lon2px(lon, z): return (lon + 180) / 360 * TS * 2 ** z
def lat2px(lat, z):
    sn = math.sin(math.radians(lat)); return (0.5 - math.log((1 + sn) / (1 - sn)) / (4 * math.pi)) * TS * 2 ** z

if os.path.exists(OUT): shutil.rmtree(OUT)
tiles = []; total = 0
(la0, lo0), (la1, lo1) = BOUNDS
# рамка в пунктах PDF
cx = np.array([(lo0 - lng0) * KX, (lo1 - lng0) * KX]); cy = np.array([(la0 - lat0) * KY, (la1 - lat0) * KY])
CX, CY = np.meshgrid(cx, cy); PX_, PY_ = m2pt(CX, CY)
clip = fitz.Rect(PX_.min() - 5, PY_.min() - 5, PX_.max() + 5, PY_.max() + 5) & page.rect
for z in range(Z0, Z1 + 1):
    mpp = 156543.03392 * math.cos(math.radians(lat0)) / 2 ** z
    k = S_PT / mpp * (1.0 if z >= 19 else 1.6)       # мелкие масштабы — чуть крупнее и сжатие (линии не пропадают)
    pm = page.get_pixmap(matrix=fitz.Matrix(k, k), clip=clip, alpha=True)
    arr = np.frombuffer(pm.samples, np.uint8).reshape(pm.height, pm.width, pm.n).astype(np.float32)
    if pm.n == 4: pass
    del pm
    if z < 19:                                        # сглаживание перед уменьшением
        arr = ndimage.gaussian_filter(arr, (0.7, 0.7, 0))
    CH = [np.ascontiguousarray(arr[..., c]) for c in range(4)]; del arr
    print('z%d: %d × %d px' % (z, CH[0].shape[1], CH[0].shape[0]), flush=True)
    x0, x1 = lon2px(lo0, z), lon2px(lo1, z); y0, y1 = lat2px(la1, z), lat2px(la0, z)
    n = 0
    for ty in range(int(y0 // TS), int(y1 // TS) + 1):
        py = ty * TS + np.arange(TS) + 0.5
        lat = np.degrees(np.arctan(np.sinh(math.pi * (1 - 2 * py / (TS * 2 ** z)))))
        for tx in range(int(x0 // TS), int(x1 // TS) + 1):
            px = tx * TS + np.arange(TS) + 0.5
            lon = px / (TS * 2 ** z) * 360 - 180
            LO, LA = np.meshgrid(lon, lat)
            X, Y = (LO - lng0) * KX, (LA - lat0) * KY
            qx, qy = m2pt(X, Y)
            sx = (qx - clip.x0) * k - 0.5; sy = (qy - clip.y0) * k - 0.5
            out = np.stack([ndimage.map_coordinates(ch, [sy, sx], order=1, mode='constant', cval=0) for ch in CH], -1)
            if DEM is not None:
                inside = DEM.contains_points(np.c_[X.ravel(), Y.ravel()]).reshape(X.shape)
                out[inside] = 0
            a = out[..., 3]
            if a.max() < 8: continue
            out[..., :3] = np.where(a[..., None] > 0, out[..., :3] * 255 / np.maximum(a, 1e-3)[..., None], 0)   # MuPDF — premultiplied
            im = Image.fromarray(out.clip(0, 255).astype(np.uint8), 'RGBA')
            fn = os.path.join(OUT, str(z), str(tx), '%d.webp' % ty); os.makedirs(os.path.dirname(fn), exist_ok=True)
            im.save(fn, 'WEBP', lossless=True, quality=60, method=4)
            tiles.append('%d/%d/%d' % (z, tx, ty)); n += 1; total += os.path.getsize(fn)
    print('  плиток %d, всего %.1f МБ' % (n, total / 1e6), flush=True)
    del CH
json.dump({'version': 'topo2019', 'minZoom': Z0, 'maxZoom': Z1, 'bounds': BOUNDS, 'tiles': tiles,
           'note': 'Топосъёмка 2019 (PDF): без коммуникаций, высотных отметок и сетки; снесённое вырезано. Демо 003.'},
          open(os.path.join(OUT, 'index.json'), 'w'))
print('готово', len(tiles), '%.1f МБ' % (total / 1e6))
