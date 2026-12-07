# Market-bid qualification

Qualification evaluated 322,080 full games on 161,040 independent paired deals. The frozen routing rule enables bold market bidding in 87 of 248 supported count/setup combinations. Existing Hard remains the choice in the other supported settings. The [full table](cells.csv) includes all 256 input combinations and identifies the eight unsupported openings.

## Coverage

| Seats | Supported | Nominated | Passed cell check | Enabled | Enabled with individually positive adjusted bound |
| --- | ---: | ---: | ---: | ---: | ---: |
| 3 | 64 | 16 | 0 | 0 | 0 |
| 4 | 64 | 59 | 52 | 52 | 25 |
| 5 | 64 | 39 | 10 | 0 | 0 |
| 6 | 56 | 46 | 35 | 35 | 0 |

## Independent final comparisons

Each estimate is the focal win-share difference in percentage points. Brackets give the nominal paired 95% interval. The adjusted one-sided lower bounds determine qualification. Each mask gives equal weight to its setups and focal seats.

| Bank | Seats | Cells | Pairs per roster | Gain against incumbent rivals, pp | Gain against adopting rivals, pp | Qualifies |
| --- | ---: | ---: | ---: | --- | --- | --- |
| C | 3 | 0 | 0 | No selected mask | No selected mask | Incumbent retained |
| C | 4 | 52 | 3,120 | +8.17 [+6.13, +10.22], lower +5.49 | +6.20 [+4.35, +8.06], lower +3.76 | Yes |
| C | 5 | 10 | 2,400 | +4.58 [+2.52, +6.64], lower +1.87 | -0.17 [-2.12, +1.78], lower -2.73 | No |
| C | 6 | 35 | 2,520 | +2.80 [+0.96, +4.63], lower +0.39 | +6.05 [+4.26, +7.84], lower +3.70 | Yes |

The five-player mask missed the adopting-roster lower-bound requirement of −2.5 pp. No three-player cell passed the independent cell check. The four-player mask passed, so its conditional fallback required no additional games.

The ordinary four-player default (Standard map, printed deck, unrestricted initial cards, ordinary draw and discard) stays on its prior controller. Its independent cell check on 720 pairs estimated +2.22 pp with a simultaneous lower bound of −5.45 pp. The required lower bound was greater than −5 pp.

Discovery used 120 paired deals per supported cell. On fresh deals, each nominee received 720 pairs and had to gain at least one point with a simultaneous lower bound above −5 points. A positive adjusted cell bound identifies individual evidence. Other enabled cells cleared the harm guard and belong to a mask that improved on an independent bank. The full mask had to improve by at least one point against incumbent opponents with its adjusted lower bound above zero, and to have its adjusted lower bound above −2.5 points against adopting opponents. Claims apply to these rosters and setup weights. [Preregistered selection and inference](../market_bid_qualification.md)

## Provenance

Discovery, cell qualification and final validation recorded 59,520, 230,400 and 32,160 terminal games, respectively. The reference release was `eb83333387a29aad1ea99a3bc368dd26dd7e59b0`. The SHA-256 of the unmodified scientific manifest is `7ba415b9f8a73d9f62d306c35247770f0bb361fbe1937f7b722b8760937ebaa3`. Both machines used the same verified classes and controller assets. Sixteen complete cross-host fixtures matched every recorded action and chance outcome across 13,245 decisions before remote scientific play. The ledger contains two terminal runs per independent deal identity. Every pair matched its opening and pre-token histories. The scientific routing resource SHA-256 is `92a26b120583947ff01de1b64e9e111ec15b63dba97a3b852d9f54fe796eaced`.

[Canonical production routing resource](../../../server/src/main/resources/automata/market-bids-2026-12-07.json) · [Per-cell discovery, held-out bounds and route](cells.csv) · [Simulation and analysis](../market_bids.py)
