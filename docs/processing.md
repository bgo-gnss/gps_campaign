# Campaign GNSS processing in the daily network

BGÓ 2026-12-02: campaign (survey) GNSS data are processed with GAMIT together
with continuous IMO stations and combined in GLOBK with gamit-p01's FINAL
h-files of the same day, exactly as the daily IGb20 solution (`imo.24hr_itrf20`
in `~/gps-data/pos`). The points then sit in the frame of the continuous time
series, not on one field base.

## Layout

```
campaigns/
├── tools/campaign.py            stage → gamit → globk → track (one survey at a time)
└── <area>/
    ├── sites.yaml               one 4-char GAMIT code per mark, its field aliases
    └── <yyyy-mm-dd>/
        ├── survey.yaml          the day, ties, occupations (file, receiver, antenna, height)
        ├── inputs/              frozen: p01 sp3 + brdc of the day, EOP, p01 tables, station.info, lfile, OTL grid
        ├── rinex/               RINEX 2.11 GPS at `interval`, ssssddd0.yyo + occupations.yaml (the resolved occupations)
        ├── rinex_hr/            each occupation at its own rate (1 s) for track
        ├── gamit/               the GAMIT procdir (tables/, rinex/, igs/, brdc/, <doy>/, glbf/)
        ├── globk/               overlay gdl/cmd, the glred work dir, out/<yyyy>/*.org.gz + SINEX
        ├── track/               one track run per occupation and reference
        └── results/             coords.csv (network: ties + rovers), ties_check.csv,
                                 track_runs.csv, marks.csv (THE mark positions)
```

Only `*.py`, `*.yaml`, `*.md` are tracked (gps-data's allowlist `.gitignore`);
the data dirs are not.

## Running

```bash
cd ~/gps-data/campaigns
python3 tools/campaign.py stage <area>/<date>    # rovers + ties → rinex/, inputs frozen
python3 tools/campaign.py gamit <area>/<date>    # → gamit/glbf/h*.glx
python3 tools/campaign.py globk <area>/<date>    # → results/coords.csv
python3 tools/campaign.py track <area>/<date>    # → results/track_runs.csv + marks.csv
python3 tools/campaign.py marks <area>/<date>    # marks.csv again from track_runs.csv (rule changed)
python3 tools/campaign.py all   <area>/<date>
python3 tools/campaign.py compare <area>/<d0> <area>/<d1> [--bedrock FAGC,SKFC,KVSK]
                                                 # → <area>/compare_<d0>_<d1>.csv
```

Needs the IMO network (read-only mounts `/mnt_data/gamit-p01/data`,
`/mnt_data/rawgpsdata`), GAMIT/GLOBK in `~/gg`, gfzrnx, CRX2RNX, and for
Trimble raw `runpkr00` + `teqc`.

## survey.yaml

```yaml
area: svinafellsheidi
date: 2026-11-12
expt: sv26                 # 4-char GAMIT experiment (also the h-file net name)
interval: 15               # s; ties are 15 s, rovers decimated to it
source_root: ~/mnt/ananas/…/fix_for_TBC
defaults: {format: rinex, receiver: EMLID REACH RS3, antenna: EML_REACH_RS3, dome: NONE,
           height: 1.800, height_code: DHARP}
ties: [FAGC, SVIN, …]      # continuous stations: local ones + ones in the day's p01 nets
occupations:
  - {site: SP1T, file: RS3_joklar_raw_20261112100153.26O}
  - {site: SP2T, file: …, height: 1.65}          # any default can be overridden
  - {site: P1T, file: 01512200.t02, format: trimble}
```

- `format`: `rinex` (2 or 3) or `trimble` (`.T00/.T01/.T02` → Trimble convertToRinex
  in the `trm2rinex:cli-light` docker image, as receivers; runpkr00 2.00 cannot read .T02).
  A Trimble file holding several occupations is cut at its occupation events
  (flag 3; epochs while moving, flag 2, dropped). Without `site:` the mark is
  the file's marker name through sites.yaml `aliases`; without `height:` the
  file's (ARP) height.
- Receiver and antenna names as in GAMIT's `rcvant.dat` / the ANTEX; `height` to
  the ARP (`DHARP`). The RINEX header values are NOT used: Emlid writes its
  default pole height and an empty marker name.
- Several occupations of one mark in the day are spliced into one file.

## Why two estimators (BGÓ 2026-12-02)

GAMIT in the network gives the reference stations and the day's frame, but on
10–36 min occupations it resolves few ambiguities: the marks come out with
dm–m σ (2026-11-12: 4–120 cm, as svin-short found). `track` then takes each
occupation as a static baseline from reference stations held at their
position in that day's network solution.

**References.** The nearby continuous stations (SVIN, SVIE: 0.1–1 km) are refs
even though they sit on the landslide: their position is the day's network
estimate, so their motion is measured that day, not assumed (they move
< 1 mm in a day; the day's σ is 2–4 mm). Only they fix 10–36 min
occupations. A bedrock station (FAGC, 17 km) is the independent check:
SKFC/KVSK (9–18 km) fixed ~10 % and were dropped.

**Rule (`marks`).** A run counts with ≥ `min_fixed` (0.9) of its ambiguities
fixed, and fixed runs must agree (`agree_mm: {h: 30, u: 60}`): a "fixed" run
can be wrong (2019 ST10: FAGC 26/27 fixed, 15 cm from SVIN and SVIE, which
agreed). The mark is the mean of the largest agreeing group. `quality`:
`agree` (≥ 2 agree, none left out), `outlier` (≥ 2 agree, one fixed run left
out), `single` (one fixed run), `disagree`, `unfixed` (best run given; dm
level, not a motion). marks.csv lists every run's `fixed/biases dN/dE/dU`
(mm from the mark), so a `single` with a near-fixed second run shows it.

```yaml
track:
  refs: [SVIN, SVIE, FAGC]
  min_fixed: 0.9
  agree_mm: {h: 30, u: 60}
  options:                        # extra track commands per ref (REF/ROVER → site names)
    SVIN: [bf_set 5 20, amb_cycle 20 8]
    FAGC: [bf_set 5 20, amb_cycle 20 8, atm_stats, "  REF 0 0 0", "  ROVER 0 0 0", ""]
  hr_files: {FAGC: ~/…/base/FAGC220?.19o}   # 1 s files where the archive has none
```

**Track settings (grid 2026-12-02, against the short baselines):**
- `bf_set 5 20`: the Emlid RS3 drops single epochs every ~100 s; track's
  default (gap 1) puts a new bias on every satellite there. At 15 s (2019
  SVIN/SVIE) `bf_set 2 10` (20 epochs = 5 min was too many).
- `amb_cycle 20 8` (relative rank 8, default 20): fixed SP5B/SP7B/SP8B/ST1N/
  ST1S 2026 from both SVIN and SVIE, agreeing 1–7 mm H.
- 17 km (FAGC), `mode long` estimates the zenith delay (0.1 m, 1 mm/epoch: set
  for 30 s data); over 10 min it follows Up: 45–100 mm off. No atmosphere
  (`atm_stats REF/ROVER 0 0 0`) gave 1–24 mm H, 1–44 mm U. ion_stats,
  float_type, atm_modelc GPT changed nothing; `mode short` was worse.
- 2026 FAGC still fixes poorly on the Emlid (noisy MW-WL, ±0.5 cycle): it
  rarely passes, which the rule handles.
- A multi-line command (atm_stats) must end with an empty line, or the
  following commands are swallowed.

**Option sets per reference (BGÓ 2026-12-04).** No single set fixes every
mark: SP1T against SVIN fixed 5/13 with the tuned 2019 set but 13/13 with
`bf_set 2 10` alone, and 3/13 with the tuned 2026 set but 54/58 with none
(both within 9 mm H of SVIE). A reference may therefore list named sets, the
first primary:

```yaml
  options:
    SVIN:
      tuned: [bf_set 5 20, amb_cycle 20 8]   # primary
      plain: []                              # fallback
```

track runs every set (`track/<SITE_hhmm>/SVIN_plain/`, track_runs.csv `opts`).
marks counts by STATION: a group holds at most one run per station (two sets
of one station are not two confirmations), `single` = one station fixed, and
a primary set wins a tie, so a mark the primary set resolves keeps that
solution. With tuned + plain on SVIN and SVIE, SP1T became `agree` in both
years and ST1N 2026 too (SVIE:plain 112/116 where tuned fixed 13/116);
every other mark kept its position to 0.05 mm.
- Trimble 5800 (2019) logs nothing between marks (flag 2 has no epochs): no
  longer rover window than the occupation.

## compare

`compare <d0> <d1>` gives each mark's motion relative to the mean of the
bedrock stations (`--bedrock`; plate motion and the Vatnajökull uplift
removed). Their spread (2019→2026: N 10, E 27, U 65 mm) is the floor, mostly
in Up (the GIA gradient). `usable` = both surveys agree/single/outlier.

## What the steps do

- **stage**: each occupation → gfzrnx (RINEX 2.11, GPS only, `interval`,
  marker/receiver/antenna/height from the yaml); ties from the RINEX archive
  (15 s, 24 h); p01's sp3 of the day (final `igf` first, never ultra-rapid),
  broadcast, EOP, tables (from svin-short's p01 copies), station.info +
  lfile from `DATABASE/GAMIT`, the FES2004 OTL grid.
- **gamit**: tables = p01's with the short-occupation changes of svin-short
  (decimation 1, autcln short gaps/biases, `minxf 1`, `-minspan 0.02`);
  station.info = p01's rows of the ties + one row per rover occupation; the
  session spans the rovers' data ± 30 min. Orbit: `-orbit igsf` on p01's file.
- mark codes must be free: gamit refuses one that p01's L-file or station.info
  already has (STP1 is St Paul, Minnesota — the a priori came from there).
- **track / marks / compare**: above.
- **globk**: the day's gdl from p01's GLX_final h-files (`make_gdl.sh`, ten
  nets) plus ours, through `make_daily_sinex.sh` with p01's `icel.cmd.<yy>` —
  the same glred + glorg (IGb20) as the daily archive. coords.csv from the
  glorg PBOP lines.

## Checks to make on a new survey

- every occupation in the o-file and in coords.csv (missing = GAMIT dropped it);
- the ties in coords.csv within mm of that day's `imo.24hr_itrf20` .pos;
- rovers against the field solution (e.g. Emlid .pos, TBC) at the cm level;
- antenna heights: a wrong height is a dm–m Up jump between surveys.

## Surveys

| area | date | expt | notes |
|---|---|---|---|
| svinafellsheidi | 2026-11-12 | sv26 | Emlid RS3, 13 marks, p01 ice4 failed that day (VFLN not on its L-file) |
| svinafellsheidi | 2019-08-08 | sv19 | Trimble 5800 .T02 (TBC project): p1t…p9b, tp1, tp1n, tp2n, tp2s; no 1 Hz archive (FAGC 1 s from the TBC base/) |

## The checked tier (BGÓ 2026-12-04)

The 90 % rule is all-or-nothing. In 2019 it lost SP5B and ST1N although
FAGC fixed 80 % and 79 % of their ambiguities and the independent GLOBK
network solution confirmed both horizontally. At ST1N the two short
baselines agreed with each other 84 cm east: a shared wide-lane error, which
GLOBK and FAGC reject. Their FAGC Up moved 10–30 cm between track settings,
so it can't be trusted.

When no run passes `min_fixed`, the best run with ≥ `checked.min_fixed`
(0.75) fixed is `checked` if its horizontal position is within `nsigma` (2)
of the mark's GLOBK position and GLOBK's horizontal σ is ≤ `max_sigma_h_mm`
(50). `checked` is HORIZONTAL ONLY:

- export: sn/se = `sigma_h_mm` (10), su empty;
- compare/slip: `usable` True, `usable_up` False;
- maps: dashed arrow or T line, no vertical, "(lárétt)" label.

The network check rules out gross cycle errors (19 or 86 cm), not the last
centimetre, hence the larger σ. ST2N 2019 stays unresolved: nothing fixes
(≤ 2/7) and its GLOBK σ is 10–12 cm.

```yaml
track:
  checked: {min_fixed: 0.75, nsigma: 2, max_sigma_h_mm: 50, sigma_h_mm: 10}   # defaults; false = off
```

**Up not trusted (sites.yaml `horizontal_only`).** A mark whose solution
passed the rule but whose Up is not believed is listed with its reason, e.g.
`ST2S: "Up +72 mm in 46 d from one reference; ascending InSAR disagrees"`.
compare/slip set `usable_up` False, export leaves `su_mm` empty and names the
reason in the header, the figures draw it as horizontal only. Its horizontal
σ stays its own (unlike `checked`).

