# Meluanalyysi – tieliikennemelu Katajanokalla

```
meluanalyysi/
├── index.html                ← karttasivu ja säätimet
├── data/
│   ├── scene.json            ← rakennukset, kadut ja mallin kertoimet
│   └── receivers.json        ← laskentapisteet ja niiden vaimennussummat
└── malli/
    ├── prep_noisemodelling.py ← lähtöaineiston esikäsittely
    ├── noise_model.py         ← melun leviämislaskenta
    ├── export_web.py          ← tulos sivun JSON-tiedostoiksi
    └── RoadCnossos_2020.json  ← CNOSSOS-EU-päästökertoimet
```

## Näin sivu toimii

- `noise_model.py` laskee kerran, kuinka paljon jokaisen tien pistelähteen ääni
  vaimenee matkalla jokaiseen laskentapisteeseen. Rakennukset varjostavat
  oikeilla korkeuksillaan. Tulos tallennetaan tiedostoon `data/receivers.json`.
- Sivu laskee selaimessa tieliikenteen päästön uudelleen CNOSSOS-EU-kaavoilla
  säätimien mukaan ja summaa tuloksen jokaiseen pisteeseen. Siksi kartta päivittyy heti
  eikä palvelinta tarvita.

## Mallin ajaminen uudelleen

Tarvitaan Python sekä paketit `geopandas`, `rasterio` ja `numba`.

1. Tallenna QGISissa rakennukset (HSY `ilmasto_ja_energia:rakennukset`) ja
   liikennemäärät (Helsinki `avoindata:Ajoneuvoliikenne_liikennemaarat_viiva`)
   samaan GeoPackageen.
2. `python3 malli/prep_noisemodelling.py aineisto.gpkg lahtodata/`
3. `python3 malli/noise_model.py lahtodata/ tulos/`
4. `python3 malli/export_web.py lahtodata/ tulos/ data/`

## Oletukset ja rajoitukset

- Rakennuksen korkeus kerrosluku × 3 m. Puuttuva kerrosluku oletettu.
- Vuorokausiliikenne jaettu: päivä 78 %, ilta 14 %, yö 8 %.
- Nopeusrajoitukset päätelty katuluokasta: kokoojakadut 40 km/h, tonttikadut 30 km/h.
- Sähköautolta lasketaan vain rengasmelu.
- Ei julkisivuheijastuksia, joten katukuilut ovat 1–3 dB todellista hiljaisempia.
  Raitiovaunut eivät ole mukana.

Paikallisesti sivu avataan palvelimen kautta (`python -m http.server` tässä
kansiossa), ei tuplaklikkaamalla.
