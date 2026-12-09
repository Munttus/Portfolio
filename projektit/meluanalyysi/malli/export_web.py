"""Muuntaa noise_model.py:n tuloksen sivun JSON-tiedostoiksi.

Käyttö: python3 export_web.py lahtodata/ tulos/ ../data/
"""
import sys, json
from pathlib import Path
import numpy as np
import geopandas as gpd

IN, RES, OUT = (Path(a) for a in sys.argv[1:4]); OUT.mkdir(parents=True, exist_ok=True)
T = np.load(RES / "T.npy"); meta = json.load(open(RES / "meta.json"))
d = gpd.read_file(RES / "lden_nykytila.gpkg")
b = gpd.read_file(IN / "buildings.shp"); r = gpd.read_file(IN / "roads_all.shp")
X, Y = d.geometry.x.values, d.geometry.y.values

# paikallinen koordinaatisto: metrejä vasemmasta alakulmasta (EPSG:3879)
ox = float(np.floor(min(X.min(), b.total_bounds[0]) - 20)); oy = float(np.floor(min(Y.min(), b.total_bounds[1]) - 20))
mx = float(np.ceil(max(X.max(), b.total_bounds[2]) + 20)); my = float(np.ceil(max(Y.max(), b.total_bounds[3]) + 20))

# laskentapisteet: x, y ja 64 siirtosummaa log10-muodossa (null = ei osuutta)
L = np.log10(np.maximum(T, 1e-30)).round(2)
rows = [json.dumps([round(x - ox, 1), round(y - oy, 1)] + [(v if v > -29 else None) for v in L[i].ravel().tolist()])
        for i, (x, y) in enumerate(zip(X, Y))]
(OUT / "receivers.json").write_text("[\n" + ",\n".join(rows) + "\n]\n")


def ring(g):
    parts = g.geoms if g.geom_type == "MultiPolygon" else [g]
    return [[[round(x - ox, 1), round(y - oy, 1)] for x, y in p.simplify(0.4).exterior.coords] for p in parts]


scene = {
    "meta": {**meta, "w": mx - ox, "h": my - oy, "origin_epsg3879": [ox, oy]},
    "buildings": [{"h": float(h), "r": ring(g)} for g, h in zip(b.geometry, b.HEIGHT)],
    "roads": [{"k": k, "s": int(s), "q": int(q), "c": [[round(x - ox, 1), round(y - oy, 1)] for x, y in g.coords]}
              for g, k, s, q in zip(r.geometry, r.KATU.fillna(""), r.SPEED, r.KVL)],
}
json.dump(scene, open(OUT / "scene.json", "w"), separators=(",", ":"))
print("valmis:", len(X), "pistettä")
