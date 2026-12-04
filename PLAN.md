# Netmælingar (campaigns): uppbygging til framtíðar

Drög, BGÓ + Claude 2026-12-03. Lýsing á núverandi keðju: `README.md`.
Markmið: Svínafellsheiðarúrvinnslan (2019 + 2026) verði almennt verkfæri.
Næsta svæði eða næsta mæling á þá aðeins að þurfa nýjar yaml-skrár, ekki nýjan kóða.

## 1. Þrjú lög

| Lag | Hvað | Hvar núna | Hvar það á að vera |
|---|---|---|---|
| **Hrágögn** | UBX / T01 / T02 eins og þau koma úr mörkinni | ananas vinnugögn | rawdata, í sama strúktúr og aðrar stöðvar (sér session) |
| **Kóði** | stage → gamit → globk → track → marks → compare → slip | `campaigns/tools/*.py`, ekki í git | sér pakki í gpslibrary (sjá 2) |
| **Uppsetning + niðurstöður** | `sites.yaml`, `survey.yaml`, `results/`, myndir | `~/gps-data/campaigns/<svæði>/` | óbreytt; yaml + `results/*.csv` mögulega í git, ekki millistig |

## 2. Kóðinn: pakkinn `gps_campaign`

```
gps_campaign/
├── pyproject.toml            console script: gps-campaign
├── CLAUDE.md, README.md
├── src/gps_campaign/
│   ├── config.py             load survey.yaml + sites.yaml, schema-tékk, kóðaárekstrar við p01
│   ├── stage.py              UBX/T02 → RINEX, split_occupations, crux, ties, inputs
│   ├── gamit.py              lota, station.info, lfile, sh_gamit
│   ├── globk.py              p01 h-skrár + okkar, glorg tvisvar → coords.csv, ties_check.csv
│   ├── track.py              track_options, track_one, ref_rinex, samhliða keyrsla
│   ├── marks.py              agreeing(), marks() → marks.csv (hrein föll, auðprófuð)
│   ├── compare.py            tvær mælingar − berggrunnur → compare_*.csv
│   ├── slip.py               færsla og hraði frá upphafstíma atburðar (núv. onset_slip.py)
│   ├── plots/
│   │   ├── series.py         tímaraðir (núv. onset_ts_*, svie_svin_*)
│   │   └── maps.py           hraðakort + heildarfærslukort (núv. onset_*_map)
│   └── cli.py
└── tests/
    ├── test_marks.py         agree / outlier / single / disagree / unfixed tilfelli
    ├── test_track_options.py REF/ROVER, atm_stats auða línan, mode-yfirskrift
    └── test_slip.py          tilbúin braut + þekkt slip → sama svar
```

Háð: `gps_analysis` (evaluate_record), `geo_dataread` (plate_velocity_neu, .pos), `gtimes`.
Utanaðkomandi tól: GAMIT/GLOBK, track, gfzrnx og trm2rinex (docker).

### CLI

```
gps-campaign stage|gamit|globk|track|all  <svæði>/<dags>
gps-campaign marks    <svæði>/<dags>
gps-campaign compare  <svæði>/<d0> <svæði>/<d1>
gps-campaign slip     <svæði>/<d0> <svæði>/<d1> --event <events.yaml id>
gps-campaign plot     <svæði>/<event-mappa>  [ts|map|total|background]
gps-campaign status   <svæði>              # hvaða skref eru búin í hverri mælingu
```

## 3. Uppsetning: harðkóðun fer í yaml

Núverandi harðkóðanir sem eiga að flytjast:

| Í kóða núna | Fer í |
|---|---|
| `--onset 2026-09-27` | events.yaml (`--event svinafellsheidi-2026-09-landslide` les onset þaðan) |
| `--stations SVIN,SVIE` (bakgrunnur) | `sites.yaml` → `analysis.background: [SVIN, SVIE]` |
| `--bedrock FAGC,SKFC,KVSK` | `sites.yaml` → `analysis.bedrock` |
| ramminn `itrf14` | `analysis.frame` |
| kortarammi, merkingar, ST1N merki ofan við | `sites.yaml` → `map:` (region, label_offsets) |
| track viðmiðanir og stillingar | er þegar í `survey.yaml` (`track:`) |

Dæmi um viðbót í `sites.yaml`:

```yaml
analysis:
  frame: itrf14
  background: [SVIN, SVIE]      # meðalferill sem punktarnir fylgja fyrir atburð
  bedrock: [FAGC, SKFC, KVSK]   # dregið frá í compare
  same_period: true             # SVIN/SVIE metnar yfir sama tímabil og punktarnir
map:
  region: auto
  label_offsets: {ST1N: [0, 0.3]}
```

## 4. Niðurstöður: ein mappa fyrir hvern atburð

```
<svæði>/
├── sites.yaml
├── <dags>/ ...                        óbreytt
├── compare_<d0>_<d1>.csv
└── events/<event-id>/                 (núv. onset_2026/)
    ├── slip.csv
    ├── slip.json                      hvaða mælingar, ferlar, rammamunur, kóðaútgáfa
    └── *.png / *.pdf
```

`slip.json` skráir hvað fór inn í útreikninginn, svo hægt sé að endurgera myndirnar
seinna þótt detrend-ferlarnir breytist.

## 5. Röð verka

1. ✅ 2026-12-03/04 **Heimili kóðans** (ákvörðun, sjá 6). Síðan `git mv`-ígildi: færa `tools/` óbreytt í nýja repo-ið, fyrsta commit = núverandi ástand.
2. ✅ 2026-12-04 Skipta `campaign.py` í einingar (hrein endurskipan, engin hegðunarbreyting). Próf: endurkeyra `marks` + `compare` á báðum mælingum → eins csv.
3. ✅ 2026-12-04 Próf fyrir `marks`, `track_options` og `slip`.
4. ✅ 2026-12-04 `slip` + `plot` sem skref; harðkóðanir í yaml (3). Próf: slip.csv eins og núna.
5. ✅ 2026-12-04 `status`-skipun.
6. rawdata (sér session): stage les beint þaðan í stað vinnugagna.
7. ✅ 2026-12-04 margar stillingasamstæður á viðmiðun (SP1T tapið), samanburður aðeins milli ólíkra stöðva.

## 6. Opnar ákvarðanir

- **Hvar á kóðinn að vera?** (a) nýr pakki `gpslibrary/gps_campaign` (mælt með: sama
  mamba-umhverfi, sama MR-flæði); (b) undireining í `gps_analysis` (en það er "leaf math",
  ekki keyrslukeðja); (c) eigið repo utan gpslibrary.
- **Fara `sites.yaml` / `survey.yaml` / `results/*.csv` í git?** Til dæmis í gps-config-data
  (uppsetning) og gps-data (niðurstöður), eða halda þeim alveg utan git.
- **Á slip-aðferðin heima í `gps_analysis`?** Hún er hrein stærðfræði (ferill + tveir
  punktar → færsla og hraði) og gæti nýst á fleiri en netmælingar.
