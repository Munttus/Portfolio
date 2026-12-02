# Tonttikartoitus – käyttämätön rakennusoikeus Helsingissä

```
tonttikartoitus/
├── index.html            ← karttasivu (Leaflet)
├── esikasittely.py       ← laskee data/tontit.geojson Helsingin avoimesta datasta
└── data/tontit.geojson   ← valmis aineisto, yksi kohde per tontti
```

## Näin sivu toimii

- `esikasittely.py` yhdistää kaavayksiköt ja rakennukset. Jokaisen rakennuksen
  kerrosala jaetaan tonteille sen mukaan, kuinka suuri osa pohjasta on kunkin tontin
  puolella. Lopputulos on `vapaa = rakennusoikeus − rakennettu kerrosala`.
- Sivu lataa valmiin GeoJSONin kerran. Suodatus ja väritys tapahtuvat selaimessa,
  joten palvelinta ei tarvita.

## Aineiston päivittäminen

1. Lataa uudet tiedostot Helsingin WFS-rajapinnasta (avaa linkit selaimessa):
   - Kaavayksiköt:
     `https://kartta.hel.fi/ws/geoserver/avoindata/wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=avoindata:Kaavayksikot&outputFormat=application/json&srsName=EPSG:4326`
   - Rakennukset:
     `https://kartta.hel.fi/ws/geoserver/avoindata/wfs?service=WFS&version=2.0.0&request=GetFeature&typeNames=avoindata:Rakennukset_alue_rekisteritiedot&propertyName=geom,i_kerrosala,c_kayttark,c_valmpvm,i_kerrlkm&outputFormat=application/json&srsName=EPSG:4326`
2. Aja: `python3 esikasittely.py kaavayksiköt.geojson rakennukset.geojson data/tontit.geojson`
   (tarvitsee vain Pythonin ja numpyn).
3. Päivitä sivun alalaitaan aineiston hakupäivä.

## Rajoitukset

- Käyttötarkoitus on SeutuRAMAVA-luokitus, ei virallinen kaavamerkintä.
- Rakenteilla olevat rakennukset puuttuvat, joten työmaatontit näkyvät tyhjinä.
- Puuttuvat kerrosalat (rakennukset ≥ 40 m²) on arvioitu pohjapinta-alasta.
