"""Katajanokka – yksinkertaistettu tieliikennemelumalli (CNOSSOS-EU -pohjainen).

Emissio: CNOSSOS-EU 2020 -kertoimet (rengas- ja moottorimelu, oktaavikaistat).
Leviäminen (pisteestä pisteeseen, oktaavikaistoittain):
  - geometrinen leviäminen 20 log d + 11
  - ilman absorptio (ISO 9613-1, 15 °C, 70 %)
  - kova maa (G = 0) -> -3 dB
  - diffraktio rakennusten yli: "kuminauhapolku" rakennusten korkeusprofiilin
    yläverhokäyrää pitkin, CNOSSOS:n diffraktiokaava (C'' monelle reunalle)
Ei mukana: heijastukset julkisivuista, sivuttainen diffraktio, maaston muodot.

Tulos selainta varten: jokaiselle laskentapisteelle siirtosummat
T[piste, nopeusryhmä, ajoneuvoluokka, kaista] = Σ Q·ℓ·10^(-A/10),
joista selain laskee tason millä tahansa nopeudella / sähköistysasteella.
"""
import sys, json
from pathlib import Path
import numpy as np
import geopandas as gpd
from shapely.geometry import Point
from rasterio import features
from rasterio.transform import from_origin
from numba import njit, prange

IN = Path(sys.argv[1]); OUT = Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True)
COEF = json.load(open(Path(__file__).with_name("RoadCnossos_2020.json")))

GRID = 10.0          # laskentapisteväli (m)
ZR = 4.0             # laskentapisteen korkeus (m)
ZS = 0.05            # lähteen korkeus (m), CNOSSOS
SEG = 5.0            # tieosuuksien pilkkominen pistelähteiksi (m)
STEP = 1.5           # profiilin näytteenottoväli (m)
DMAX = 600.0         # suurin laskentaetäisyys (m)
RES = 1.0            # rakennusrasterin solukoko (m)
MAXDIST_ROAD = 160.0 # laskentapisteet korkeintaan tämän matkan päässä tiestä
FREQ = np.array([63, 125, 250, 500, 1000, 2000, 4000, 8000], float)
ALPHA = np.array([0.1, 0.3, 1.1, 2.8, 5.0, 9.0, 22.9, 76.6])  # dB/km
CATS = ["LV", "MV", "HGV", "WBV"]
GROUPS = [30, 40]

bld = gpd.read_file(IN / "buildings.shp")
rd = gpd.read_file(IN / "roads_all.shp")

# ---- rakennusrasteri ------------------------------------------------------
minx, miny, maxx, maxy = rd.total_bounds
minx, miny = min(minx, bld.total_bounds[0]) - 50, min(miny, bld.total_bounds[1]) - 50
maxx, maxy = max(maxx, bld.total_bounds[2]) + 50, max(maxy, bld.total_bounds[3]) + 50
W, H = int((maxx - minx) / RES) + 1, int((maxy - miny) / RES) + 1
tr = from_origin(minx, maxy, RES, RES)
b_sorted = bld.sort_values("HEIGHT")
hrast = features.rasterize(((g, h) for g, h in zip(b_sorted.geometry, b_sorted.HEIGHT)),
                           out_shape=(H, W), transform=tr, fill=0, dtype="float32")

# ---- lähteet ----------------------------------------------------------------
src = []
for _, r in rd.iterrows():
    geom = r.geometry; L = geom.length
    n = max(1, int(np.ceil(L / SEG))); l = L / n
    gi = GROUPS.index(int(r.SPEED))
    for i in range(n):
        p = geom.interpolate((i + 0.5) * l)
        # päivän tuntiliikenne -> vuorokausiliikenne (tallennetaan KVL tunneittaisena)
        q = [r[f"{c}_D"] * 12 / 0.78 for c in CATS]
        src.append((p.x, p.y, gi, l, *q))
src = np.array(src, float)
print("lähteitä", len(src))

# ---- laskentapisteet ----------------------------------------------------------
xs = np.arange(minx + 50 + GRID / 2, maxx - 50, GRID)
ys = np.arange(miny + 50 + GRID / 2, maxy - 50, GRID)
X, Y = np.meshgrid(xs, ys); X = X.ravel(); Y = Y.ravel()
col = ((X - minx) / RES).astype(int); row = ((maxy - Y) / RES).astype(int)
inside = hrast[row, col] > 0
roads_u = rd.geometry.union_all()
near = np.array([roads_u.distance(Point(x, y)) <= MAXDIST_ROAD for x, y in zip(X, Y)])
keep = ~inside & near
X, Y = X[keep], Y[keep]
print("laskentapisteitä", len(X))


@njit(parallel=True, fastmath=True)
def run(X, Y, src, hrast, minx, maxy, res, zs, zr, step, dmax, freq, alpha, ngroups):
    nr = X.shape[0]; ns = src.shape[0]; nb = freq.shape[0]
    T = np.zeros((nr, ngroups, 4, nb))
    lam = 340.0 / freq
    Hh, Ww = hrast.shape
    for i in prange(nr):
        hx = np.empty(1200); hz = np.empty(1200)
        for j in range(ns):
            dx = X[i] - src[j, 0]; dy = Y[i] - src[j, 1]
            d = np.sqrt(dx * dx + dy * dy)
            if d > dmax:
                continue
            if d < 1.0:
                d = 1.0
            # profiili ja yläverhokäyrä (kuminauha) S -> R
            n = int(d / step)
            k = 1; hx[0] = 0.0; hz[0] = zs
            for s in range(1, n):
                t = s * step
                if t < 1.0 or t > d - 1.0:
                    continue
                px = src[j, 0] + dx * t / d; py = src[j, 1] + dy * t / d
                c = int((px - minx) / res); r = int((maxy - py) / res)
                if r < 0 or r >= Hh or c < 0 or c >= Ww:
                    continue
                h = hrast[r, c]
                if h <= 0.0:
                    continue
                # lisää piste ja poista ne, jotka jäävät verhokäyrän alle
                while k >= 2:
                    ax = hx[k - 1] - hx[k - 2]; az = hz[k - 1] - hz[k - 2]
                    bx = t - hx[k - 2]; bz = h - hz[k - 2]
                    if ax * bz - az * bx >= 0.0:
                        k -= 1
                    else:
                        break
                hx[k] = t; hz[k] = h; k += 1
            # päätepiste R
            while k >= 2:
                ax = hx[k - 1] - hx[k - 2]; az = hz[k - 1] - hz[k - 2]
                bx = d - hx[k - 2]; bz = zr - hz[k - 2]
                if ax * bz - az * bx >= 0.0:
                    k -= 1
                else:
                    break
            hx[k] = d; hz[k] = zr; k += 1
            direct = np.sqrt(d * d + (zr - zs) ** 2)
            delta = 0.0
            for m in range(1, k):
                delta += np.sqrt((hx[m] - hx[m - 1]) ** 2 + (hz[m] - hz[m - 1]) ** 2)
            delta -= direct
            e = hx[k - 2] - hx[1] if k >= 4 else 0.0     # reunojen väli
            adiv = 20.0 * np.log10(direct) + 11.0
            g = int(src[j, 2]); l = src[j, 3]
            for b in range(nb):
                a = adiv + alpha[b] * direct / 1000.0 - 3.0
                if k > 2 and delta > 0.0:
                    cpp = 1.0
                    if e > 0.3:
                        q = (5.0 * lam[b] / e) ** 2
                        cpp = (1.0 + q) / (1.0 / 3.0 + q)
                    x = 40.0 / lam[b] * cpp * delta
                    if x >= -2.0:
                        dd = 10.0 * np.log10(3.0 + x)
                        if dd > 25.0:
                            dd = 25.0
                        a += dd
                w = l * 10.0 ** (-a / 10.0)
                for c4 in range(4):
                    T[i, g, c4, b] += src[j, 4 + c4] * w
    return T


T = run(X, Y, src, hrast, minx, maxy, RES, ZS, ZR, STEP, DMAX, FREQ, ALPHA, len(GROUPS))

# ---- emissio (sama kaava kuin selaimessa) ----------------------------------------
AW = np.array([-26.2, -16.1, -8.6, -3.2, 0.0, 1.2, 1.0, -1.1])
VEH = {"LV": ["1"], "MV": ["2"], "HGV": ["3"], "WBV": ["4b"]}


def lw(cat, v, ev=0.0):
    c = COEF["vehicles"][VEH[cat][0]]
    v = max(v, 20.0)
    ar, br, ap, bp = (np.array(c[k]) for k in ("ar", "br", "ap", "bp"))
    R = 10 ** ((ar + br * np.log10(v / 70)) / 10) if ar.any() else 0 * ar
    P = 10 ** ((ap + bp * (v - 70) / 70) / 10)
    return (1 - ev) * (R + P) + ev * R  # sähköautot: vain rengasmelu


SD, SE, SN = 0.78 / 12, 0.14 / 4, 0.08 / 8
DEN = (12 * SD + 4 * SE * 10 ** 0.5 + 8 * SN * 10) / 24


def lden(T, speeds, ev=0.0, flow=1.0):
    tot = np.zeros(T.shape[0])
    for gi, v in enumerate(speeds):
        for ci, cat in enumerate(CATS):
            e = lw(cat, v, ev if cat == "LV" else 0.0) / (1000 * max(v, 20.0))
            tot += (T[:, gi, ci, :] * e * 10 ** (AW / 10)).sum(axis=1)
    return 10 * np.log10(tot * DEN * flow + 1e-12)


base = lden(T, GROUPS)
print("Lden nykytila: min %.1f  mediaani %.1f  max %.1f" % (base.min(), np.median(base), base.max()))
for lbl, sp, ev in [("kaikki 30", [30, 30], 0), ("sähkö 100 %", GROUPS, 1), ("30 + sähkö 100 %", [30, 30], 1)]:
    dlt = lden(T, sp, ev) - base
    print(f"{lbl}: muutos mediaani {np.median(dlt):.2f} dB (min {dlt.min():.2f}, max {dlt.max():.2f})")

# ---- tallennus ----------------------------------------------------------------
pts = gpd.GeoSeries(gpd.points_from_xy(X, Y), crs=3879).to_crs(4326)
np.save(OUT / "T.npy", T)
meta = {
    "n": int(len(X)), "groups": GROUPS, "cats": CATS, "freq": FREQ.tolist(), "aw": AW.tolist(),
    "den": DEN, "grid_m": GRID, "zr": ZR,
    "coef": {c: {k: COEF["vehicles"][VEH[c][0]][k] for k in ("ar", "br", "ap", "bp")} for c in CATS},
}
json.dump(meta, open(OUT / "meta.json", "w"))
np.save(OUT / "lonlat.npy", np.c_[pts.x.values, pts.y.values])
np.save(OUT / "base.npy", base)
gpd.GeoDataFrame({"Lden": base.round(1)}, geometry=gpd.points_from_xy(X, Y), crs=3879).to_file(OUT / "lden_nykytila.gpkg")
