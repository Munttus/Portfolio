"""Katajanokka – NoiseModelling-lähtöaineiston esikäsittely.

Lukee yhdistetyn GeoPackagen (rakennukset + Helsingin liikennemäärät),
laskee rakennuksille HEIGHT-sarakkeen ja teille CNOSSOS-tuntiliikenteen
(D/E/N), jakaa tiet nopeusryhmiin ja kirjoittaa shapefilet EPSG:3879:ssä.
"""
import sys, json
from pathlib import Path
import geopandas as gpd
import numpy as np

SRC = Path(sys.argv[1])
OUT = Path(sys.argv[2]); OUT.mkdir(parents=True, exist_ok=True)

# ---- Oletukset (kaikki yhdessä paikassa) ----------------------------------
KERROS_M = 3.0                      # metriä / kerros
PUUTTUVA_PIENI = 1                  # kerroksia, jos pohja-ala < 100 m2
PUUTTUVA_ISO = 5                    # kerroksia muuten (alueen mediaani)
JAKSO = {"D": (0.78, 12), "E": (0.14, 4), "N": (0.08, 8)}  # osuus KVL:stä, tunnit
NOPEUS_KATULUOKKA = {               # oletettu nopeusrajoitus km/h
    "Alueellinen kokoojakatu": 40,
    "Paikallinen kokoojakatu": 40,
    "Tonttikatu": 30,
}

g = gpd.read_file(SRC).to_crs(3879)
bld = g[g["autot"].isna()].copy()
rd = g[g["autot"].notna()].copy()

# ---- Rakennukset ----------------------------------------------------------
kl = bld["kerrosluku"].where(bld["kerrosluku"] < 100)       # 1e9 = ei tietoa
oletus = np.where(bld.area < 100, PUUTTUVA_PIENI, PUUTTUVA_ISO)
bld["KERROKSET"] = np.where(kl.isna(), oletus, kl).astype(float)
bld["H_LAHDE"] = np.where(kl.isna(), "oletus", "kerrosluku")
bld["HEIGHT"] = bld["KERROKSET"] * KERROS_M
bld = bld.explode(index_parts=False).reset_index(drop=True)
bld["PK"] = np.arange(1, len(bld) + 1)
bld[["PK", "HEIGHT", "KERROKSET", "H_LAHDE", "geometry"]].to_file(OUT / "buildings.shp")

# ---- Tiet -----------------------------------------------------------------
c = rd[["ha", "pa", "ka", "ra", "la", "mp"]].fillna(0)
kvl = {
    "LV": c["ha"] + c["pa"],            # henkilö- ja pakettiautot
    "MV": c["ka"] + c["la"],            # kuorma-autot (2-akseliset) ja bussit
    "HGV": c["ra"],                     # ajoneuvoyhdistelmät
    "WBV": c["mp"],                     # moottoripyörät
}
puuttuu = (c.sum(axis=1) == 0) & (rd["autot"] > 0)            # vain kokonaismäärä
hv = rd["raskas_liik_pros"].fillna(5) / 100
kvl["LV"] = kvl["LV"].where(~puuttuu, rd["autot"] * (1 - hv))
kvl["MV"] = kvl["MV"].where(~puuttuu, rd["autot"] * hv)

rd["SPEED"] = rd["kl_selite"].map(NOPEUS_KATULUOKKA).fillna(30).astype(int)
out = gpd.GeoDataFrame(geometry=rd.geometry.values, crs=3879)
for p, (osuus, h) in JAKSO.items():
    for k, v in kvl.items():
        out[f"{k}_{p}"] = (v.values * osuus / h).round(2)
        out[f"{k}_SPD_{p}"] = rd["SPEED"].values.astype(float)
out["PVMT"] = "DEF"
out["KATU"] = rd["katu"].values
out["KVL"] = rd["autot"].values
out["RASKAS_PR"] = rd["raskas_liik_pros"].values
out["SPEED"] = rd["SPEED"].values
out = out.explode(index_parts=False).reset_index(drop=True)
out.insert(0, "PK", np.arange(1, len(out) + 1))

out.to_file(OUT / "roads_all.shp")
ryhmat = {}
for s, sub in out.groupby("SPEED"):
    sub.to_file(OUT / f"roads_{s}.shp")
    ryhmat[int(s)] = {
        "osuuksia": int(len(sub)),
        "katuja": sorted(sub["KATU"].dropna().unique().tolist()),
        "raskas_osuus_keskim": round(float(
            (sub[[f"{k}_D" for k in ("MV", "HGV")]].sum().sum())
            / sub[[f"{k}_D" for k in ("LV", "MV", "HGV", "WBV")]].sum().sum()), 3),
    }

meta = {
    "oletukset": {
        "kerroskorkeus_m": KERROS_M,
        "puuttuva_kerrosluku": f"{PUUTTUVA_PIENI} krs jos ala < 100 m2, muuten {PUUTTUVA_ISO} krs",
        "vuorokausijako": {k: f"{v[0]:.0%} / {v[1]} h" for k, v in JAKSO.items()},
        "nopeus_katuluokan_mukaan": NOPEUS_KATULUOKKA,
        "ajoneuvoluokat": "LV=ha+pa, MV=ka+la, HGV=ra, WBV=mp; raitiovaunut (rv) eivät mukana",
    },
    "rakennuksia": int(len(bld)),
    "kerrosluku_oletuksella": int((bld["H_LAHDE"] == "oletus").sum()),
    "tieosuuksia": int(len(out)),
    "ryhmat": ryhmat,
}
(OUT / "oletukset.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2))
print(json.dumps(meta, ensure_ascii=False, indent=2))
