"""
Tonttikartoitus – esikäsittely (Helsinki)

Laskee jokaiselle rakennettavalle kaavayksikölle (tontille) käyttämättömän
rakennusoikeuden:

    käyttämätön k-m² = rakennusoikeus − tontin rakennusten kerrosala yhteensä

Syötteet (GeoJSON, WGS 84, Helsingin avoin WFS):
    kaavayksiköt.geojson   taso Kaavayksikot
    rakennukset.geojson    taso Rakennukset_alue_rekisteritiedot
Tuloste:
    tontit.geojson         yksi kohde per tontti, valmis Leaflet-karttaan

Käyttö:  python3 esikasittely.py kaavayksiköt.geojson rakennukset.geojson tontit.geojson

Toimii pelkällä Pythonilla ja numpylla (ei geopandasia), joten sen voi ajaa
missä tahansa. Rakennuksen kerrosala jaetaan tonteille sen mukaan,
kuinka suuri osa rakennuksen pohjasta on kunkin tontin puolella.
"""
import json
import math
import sys
from collections import defaultdict

import numpy as np

# --- Asetukset -------------------------------------------------------------
# Käyttötarkoitusluokat, joita pidetään rakennettavina tontteina
RAKENNETTAVAT = {"AP", "AK", "K", "T", "C", "Y"}
# Jos rakennukselta puuttuu kerrosala ja pohja on vähintään tämän kokoinen,
# kerrosala arvioidaan pohjapinta-alasta (1 kerros). Pienemmät ovat lähes
# aina vajoja ja katoksia, ja ne ohitetaan.
ARVIO_RAJA_M2 = 40
DESIMAALIT = 5          # koordinaattien tarkkuus tulosteessa (~1 m)
SOLU_M = 250            # hakuruudukon solukoko metreinä

# Paikallinen metrinen projektio Helsingin leveysasteelle (virhe < 0,5 %).
# Riittää pinta-aloihin ja ruudukkoon ilman pyproj-kirjastoa.
KX = math.cos(math.radians(60.2)) * 111_320
KY = 110_574


def metri(coords):
    a = np.asarray(coords, dtype=float)
    return np.column_stack((a[:, 0] * KX, a[:, 1] * KY))


def polygonit(geom):
    """Palauttaa listan polygoneja, joista jokainen on lista renkaita (numpy, metreinä)."""
    if geom["type"] == "Polygon":
        polys = [geom["coordinates"]]
    else:
        polys = geom["coordinates"]
    return [[metri(r) for r in p] for p in polys]


def renkaan_ala_ja_keskipiste(r):
    x, y = r[:, 0], r[:, 1]
    x2, y2 = np.roll(x, -1), np.roll(y, -1)
    cross = x * y2 - x2 * y
    a = cross.sum() / 2
    if abs(a) < 1e-9:
        return 0.0, r.mean(axis=0)
    cx = ((x + x2) * cross).sum() / (6 * a)
    cy = ((y + y2) * cross).sum() / (6 * a)
    return abs(a), np.array([cx, cy])


def pinta_ala(polys):
    return sum(renkaan_ala_ja_keskipiste(p[0])[0]
               - sum(renkaan_ala_ja_keskipiste(h)[0] for h in p[1:]) for p in polys)


def piste_renkaassa(px, py, r):
    x1, y1 = r[:-1, 0], r[:-1, 1]
    x2, y2 = r[1:, 0], r[1:, 1]
    ylittaa = (y1 > py) != (y2 > py)
    with np.errstate(divide="ignore", invalid="ignore"):
        xl = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
    return np.count_nonzero(ylittaa & (px < xl)) % 2 == 1


def piste_polygoneissa(px, py, polys):
    for p in polys:
        if piste_renkaassa(px, py, p[0]) and not any(piste_renkaassa(px, py, h) for h in p[1:]):
            return True
    return False


def pisteet_renkaassa(P, r):
    """Vektoroitu versio: monta pistettä (N×2) yhtä rengasta vastaan."""
    x1, y1 = r[:-1, 0], r[:-1, 1]
    x2, y2 = r[1:, 0], r[1:, 1]
    px, py = P[:, :1], P[:, 1:]
    ylittaa = (y1 > py) != (y2 > py)
    with np.errstate(divide="ignore", invalid="ignore"):
        xl = x1 + (py - y1) * (x2 - x1) / (y2 - y1)
    return np.count_nonzero(ylittaa & (px < xl), axis=1) % 2 == 1


def pisteet_polygoneissa(P, polys):
    sisalla = np.zeros(len(P), dtype=bool)
    for p in polys:
        s = pisteet_renkaassa(P, p[0])
        for h in p[1:]:
            s &= ~pisteet_renkaassa(P, h)
        sisalla |= s
    return sisalla


def naytepisteet(polys, n_tavoite=150):
    """Tasavälinen pisteverkko rakennuksen pohjan sisälle (n. n_tavoite pistettä)."""
    kaikki = np.vstack([p[0] for p in polys])
    (x0, y0), (x1, y1) = kaikki.min(axis=0), kaikki.max(axis=0)
    ala = max(pinta_ala(polys), 1.0)
    vali = max(math.sqrt(ala / n_tavoite), 0.5)
    xs = np.arange(x0 + vali / 2, x1, vali)
    ys = np.arange(y0 + vali / 2, y1, vali)
    if len(xs) == 0 or len(ys) == 0:
        return np.empty((0, 2))
    gx, gy = np.meshgrid(xs, ys)
    P = np.column_stack((gx.ravel(), gy.ravel()))
    return P[pisteet_polygoneissa(P, polys)]


def pyorista_geom(geom):
    def rengas(r):
        out = []
        for x, y in r:
            pt = [round(x, DESIMAALIT), round(y, DESIMAALIT)]
            if not out or out[-1] != pt:
                out.append(pt)
        return out
    if geom["type"] == "Polygon":
        return {"type": "Polygon", "coordinates": [rengas(r) for r in geom["coordinates"]]}
    return {"type": "MultiPolygon",
            "coordinates": [[rengas(r) for r in p] for p in geom["coordinates"]]}


def main(kaava_polku, rak_polku, ulos_polku):
    # 1. Tontit: vain rakennettavat ja ne, joilla on rakennusoikeutta
    tontit = []
    for f in json.load(open(kaava_polku, encoding="utf-8"))["features"]:
        p = f["properties"]
        if p.get("kayttotarkoitusluokka_koodi") in RAKENNETTAVAT and (p.get("rakennusoikeus") or 0) > 0 and f["geometry"]:
            polys = polygonit(f["geometry"])
            kaikki = np.vstack([p_[0] for p_ in polys])
            tontit.append({"f": f, "polys": polys,
                           "bbox": (*kaikki.min(axis=0), *kaikki.max(axis=0))})
    print(f"Rakennettavia tontteja: {len(tontit)}")

    # 2. Hakuruudukko: jokainen tontti rekisteröidään soluihin, joita sen rajaus koskee
    ruudukko = defaultdict(list)
    for i, t in enumerate(tontit):
        x0, y0, x1, y1 = t["bbox"]
        for cx in range(int(x0 // SOLU_M), int(x1 // SOLU_M) + 1):
            for cy in range(int(y0 // SOLU_M), int(y1 // SOLU_M) + 1):
                ruudukko[(cx, cy)].append(i)

    # 3. Rakennukset tonteille. Rakennuksen pohjalle sijoitetaan pisteverkko,
    #    ja kerrosala jaetaan tonteille sen mukaan, kuinka suuri osa pisteistä
    #    osuu kullekin tontille. Näin usean tontin päälle ulottuva rakennus
    #    (esim. Kampin keskus) jakautuu oikein.
    summa = defaultdict(float)
    lkm = defaultdict(int)
    arvioita = defaultdict(int)
    vuodet = defaultdict(list)
    kerrokset = defaultdict(int)
    liitetty = ohitettu = 0
    MIN_OSUUS = 0.10   # tontti "omistaa" rakennuksen, jos vähintään 10 % pohjasta on sillä
    for f in json.load(open(rak_polku, encoding="utf-8"))["features"]:
        p = f["properties"]
        polys = polygonit(f["geometry"])

        kala = p.get("i_kerrosala")
        arvio = False
        if kala is None:
            pohja = pinta_ala(polys)
            if pohja < ARVIO_RAJA_M2:
                ohitettu += 1
                continue
            kala, arvio = pohja, True

        P = naytepisteet(polys)
        if len(P) == 0:  # hyvin kapea kohde: käytä keskipistettä
            isoin = max(polys, key=lambda q: renkaan_ala_ja_keskipiste(q[0])[0])
            P = renkaan_ala_ja_keskipiste(isoin[0])[1][None, :]

        ehdokkaat = set()
        kaikki = np.vstack([q[0] for q in polys])
        (bx0, by0), (bx1, by1) = kaikki.min(axis=0), kaikki.max(axis=0)
        for cx in range(int(bx0 // SOLU_M), int(bx1 // SOLU_M) + 1):
            for cy in range(int(by0 // SOLU_M), int(by1 // SOLU_M) + 1):
                ehdokkaat.update(ruudukko.get((cx, cy), ()))

        jaljella = np.ones(len(P), dtype=bool)
        osuudet = {}
        for i in ehdokkaat:
            x0, y0, x1, y1 = tontit[i]["bbox"]
            if x1 < bx0 or x0 > bx1 or y1 < by0 or y0 > by1:
                continue
            s = jaljella.copy()
            s[jaljella] = pisteet_polygoneissa(P[jaljella], tontit[i]["polys"])
            if s.any():
                osuudet[i] = s.sum() / len(P)
                jaljella &= ~s
            if not jaljella.any():
                break
        if not osuudet:
            continue
        liitetty += 1
        for i, osuus in osuudet.items():
            summa[i] += kala * osuus
            if osuus >= MIN_OSUUS:
                lkm[i] += 1
                arvioita[i] += arvio
                if p.get("c_valmpvm"):
                    vuodet[i].append(int(p["c_valmpvm"][:4]))
                if p.get("i_kerrlkm"):
                    kerrokset[i] = max(kerrokset[i], int(p["i_kerrlkm"]))
    print(f"Rakennuksia liitetty tontteihin: {liitetty}, pieniä ohitettu: {ohitettu}")

    # 4. Tulostiedosto
    ulos = []
    for i, t in enumerate(tontit):
        p = t["f"]["properties"]
        ro = p["rakennusoikeus"]
        rak = round(summa[i])
        ala = p.get("rekisteriala") or round(pinta_ala(t["polys"]))
        ulos.append({
            "type": "Feature",
            "geometry": pyorista_geom(t["f"]["geometry"]),
            "properties": {
                "tunnus": p["kaavayksikkotunnus"],
                "osoite": p.get("osoite"),
                "luokka": p["kayttotarkoitusluokka_koodi"],
                "kaava": p.get("kaavatunnus"),
                "ala": round(ala),                      # tontin pinta-ala m²
                "ro": ro,                               # rakennusoikeus k-m²
                "et": round(ro / ala, 2) if ala else None,  # tonttitehokkuus
                "rak": rak,                             # rakennettu k-m²
                "vapaa": max(ro - rak, 0),              # käyttämätön k-m²
                "kaytto": round(rak / ro * 100) if ro else None,  # käyttöaste %
                "rak_lkm": lkm[i],
                "vanhin": min(vuodet[i]) if vuodet[i] else None,
                "kerroksia": kerrokset[i] or None,
                "arvio": arvioita[i] > 0,               # sisältää arvioidun kerrosalan
            },
        })
    with open(ulos_polku, "w", encoding="utf-8") as fh:
        json.dump({"type": "FeatureCollection", "features": ulos}, fh,
                  ensure_ascii=False, separators=(",", ":"))
    print(f"Kirjoitettu {len(ulos)} tonttia -> {ulos_polku}")


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*sys.argv[1:])
