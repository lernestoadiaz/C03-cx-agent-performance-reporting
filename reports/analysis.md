# Analysis — answers to BQ1–BQ5

> **Status:** v1.0 (C03-T12). Published period 2026-06-29 → 2026-09-27 (13 ISO weeks), run `23bef1aa1406`, seed 20261217.
> Every figure below is in `reports/analysis/figures.json`, produced by `python -m src.analysis` from the published run; `tests/test_analysis.py` fails if the saved figures drift from a fresh run. BQ2 statuses and streaks are computed by `apps_script/Logic.gs` (the sheet's own code, run in Node) with the targets of the sheet (`reports/analysis/targets.csv`); they are identical to the public `scorecard_week` tab (753 rows).
> **Synthetic data.** The stories P1–P7 were planted on purpose (`data_generation.md` §6). The value shown here is that the pipeline and the analysis recover them and quantify them correctly, not the discovery itself.
> Every KPI is `SUM(numerator) / SUM(denominator)` over agent-day rows (`kpi_catalog.md` §4).

## Summary

| BQ | Question | Answer |
|---|---|---|
| BQ1 | How does productivity evolve by agent, team and week? | Stable. Company CPH 6.58 (IPH 6.78, Productive Time 86.1 %); without the new hires and the day with a missing export, weekly CPH stays within 6.59–6.73. Team differences come from the channel mix, not from performance |
| BQ2 | Who meets the CPH, AHT, CSAT and QA targets, and for how long? | Boreal meets CPH and AHT in all 13 weeks. Delta is off QA in 8 of 13 weeks (75.1 vs 83.8 for the rest) and off CSAT in 6 of 13. Cedar's CPH is off in 7 weeks because the team CPH target ignores its mix of voice and blended agents. 17–20 agents per KPI were off target for ≥ 2 consecutive weeks, and low CSAT is concentrated in a few agents per team |
| BQ3 | Do the fastest agents sacrifice quality? | Moderately, yes. Slower handle time goes with higher CSAT (Spearman 0.40) and higher QA relative to the team (0.28). The faster half scores ~82 % CSAT vs ~89 % for the slower half |
| BQ4 | How many weeks until a new hire reaches 90 % of peer CPH and ≤ 110 % of peer AHT? | About 9 weeks for the median new hire, the first week it meets both conditions. By the end of the period 2 of 5 sustain both (from weeks 2 and 8), 1 more met them in a single week, and the 2 blended hires had not. The weeks depend on the thresholds: 4–5 weeks at 80 % / 120 % to 85 % / 115 %, not reached at 95 % / 105 % (see BQ4) |
| BQ5 | How much would KPIs change if data problems were ignored? | Identity gaps are small (0.27 % of interactions), but export defects are not: totals rows would double AHT (466 s → 935 s), a re-exported file inflates that day's CPH by 48 %, and matching names as typed would lose 18 % of CSAT responses and QA evaluations |

## BQ1 · Productivity by agent, team and ISO week

**Company level.** CPH 6.58, IPH 6.78, IPC 1.03 interactions per contact, Productive Time 86.1 %. The weekly series moves between 6.38 and 6.70. Two weeks stand out, and both are explained:

| Week | CPH (all agents) | CPH (steady) | Productive Time (all) | Why it moves |
|---|---|---|---|---|
| 2026-07-27 | 6.67 | 6.70 | 80.1 % | The 5-hire cohort starts in *Training* (non-productive state) |
| 2026-08-03 | 6.38 | 6.67 | 86.6 % | Ticket export of 2026-08-08 is missing (X6) and the cohort is in its second week |
| 2026-08-17 | 6.56 | 6.69 | 85.3 % | A sixth hire (E1051) starts training |

*Steady* excludes the six agents hired during the period and the day with a missing export; it stays within 6.59–6.73 every week. Reading the raw weekly line without that context would suggest a productivity drop that did not happen.

**By channel and team.** CPH is not comparable across channels: voice 5.77, blended 6.85, digital 7.94 (`D-C03-10`). Team totals mostly reflect each team's mix:

| Team | Agents by skill | CPH | Voice | Blended | Digital | First 4 weeks → last 4 |
|---|---|---|---|---|---|---|
| Aurora | 9 voice · 2 blended · 1 digital | 6.31 | 5.90 | 7.26 | 7.26 | 6.44 → 6.21 |
| Boreal | 2 voice · 5 blended · 4 digital | 7.54 | 6.19 | 7.49 | 8.30 | 7.59 → 7.54 |
| Cedar | 5 voice · 6 blended | 6.18 | 5.70 | 6.54 | — | 6.27 → 6.15 |
| Delta | 4 voice · 5 blended · 2 digital | 6.47 | 5.78 | 6.44 | 7.95 | 6.56 → 6.45 |
| Ember | 5 voice · 4 blended · 3 digital | 6.42 | 5.45 | 6.85 | 7.64 | 6.43 → 6.47 |

Agent counts include everyone who worked in the team during the period (hires, leavers and the agent who moved). Boreal leads because 9 of its 11 agents work tickets; within the same channel, Boreal's voice (6.19) and blended (7.49) agents are also the most productive. Aurora's slight decline (6.44 → 6.21) comes from two voice hires in ramp-up (E1051, E1052): without them, Aurora goes from 6.44 to 6.51.

**By agent.** Agent CPH over the period (agents with ≥ 40 productive hours), 10th–50th–90th percentile: voice 5.04 · 5.56 · 6.72; blended 5.72 · 6.76 · 8.19; digital 7.15 · 7.97 · 8.83. Agent comparisons must stay within a skill.

**P3 · agent moving team (recovered).** Julia Cruz (E1012) moves from Boreal to Ember on 2026-08-28: her 52 days before count for Boreal and her 26 days after for Ember, because the team is taken from the team history on each date (CPH 8.52 before, 8.38 after).

**P7 · weighted vs average of averages (recovered).** Company AHT is 466.3 s when weighted by calls and 477.6 s as the average of daily agent AHT (+11.3 s, +2.4 %). The gap is largest for agents with uneven daily volume, such as the new hires E1054 (+39.6 s) and E1052 (+34.2 s), whose first days have few, long calls. Averaging agent CPH instead of weighting moves a team-week value by up to 0.24 contacts per hour. This is why Sheets and Looker re-aggregate numerators and denominators and never average ratios.

## BQ2 · Target attainment and streaks

Targets in force: CPH by skill (voice 5.5, blended 6.5, digital 7.5) and 6.5 for team rows; AHT ≤ 480 s (Aurora: 450 s until 2026-08-02, then 470 s, a demo of a mid-period change); CSAT ≥ 85 %; QA ≥ 80; agent E1001 CPH 5.0 from 2026-08-10 (demo; E1001 left on 2026-08-03, so this rule never applies to a published row). Status bands: *Near* is within 5 % of the target (`report_design.md` §3). A week is compared with the target in force on the agent's or team's last active day of that week.

**Team-weeks by status (13 weeks)**

| Team | CPH on · near · off | AHT on · near · off | CSAT on · near · off | QA on · near · off | Status in the last week (CPH / AHT / CSAT / QA) |
|---|---|---|---|---|---|
| Aurora | 2 · 8 · 3 | 11 · 2 · 0 | 7 · 5 · 1 | 13 · 0 · 0 | Near / On / Near / On |
| Boreal | 13 · 0 · 0 | 13 · 0 · 0 | 3 · 6 · 4 | 12 · 1 · 0 | On / On / On / On |
| Cedar | 0 · 6 · 7 | 6 · 7 · 0 | 12 · 1 · 0 | 12 · 1 · 0 | Off / Near / On / On |
| Delta | 5 · 8 · 0 | 9 · 4 · 0 | 1 · 6 · 6 | 0 · 5 · 8 | On / On / Near / Near |
| Ember | 2 · 10 · 1 | 1 · 12 · 0 | 11 · 2 · 0 | 13 · 0 · 0 | Near / Near / On / On |

Longest run of consecutive off-target weeks per team: Delta CSAT 4 and QA 2; Boreal CSAT 4; Aurora CPH 3; Cedar CPH 3.

Findings:
- **P1 · Delta's QA (recovered).** Delta's QA is 75.1 against 83.8 for the other teams (−8.6 points), off target in 8 of 13 weeks and never on target. Its CSAT is also the lowest (81.9 %). Its critical-fail rate (4.2 %) is close to Boreal's (4.1 %), so the gap is in the overall score, not in critical errors.
- **Low CSAT is concentrated in a few agents.** Without its three lowest-CSAT agents, every team's CSAT rises 4.7–8.2 points (Boreal 82.0 % → 90.1 %, Delta 81.9 % → 87.9 %). Boreal (off target 4 weeks in a row) carries Julia Cruz (E1012, 21 % before her move) and the fast agent Lucía Ortiz (E1018, 63 %); Delta carries Jimena Morales (E1040, 34 %). Julia Cruz's and Jimena Morales's values are not planted stories: they come from the random quality trait of the generator (the two lowest draws). In a real operation they would be the first coaching conversations.
- **Cedar's CPH is a target problem.** Cedar has no digital agents, so a single 6.5 team target is out of reach for its channel mix (voice 5.70, blended 6.54), even though both channels meet their own skill targets (5.5 and 6.5) over the period. The team-row target should be weighted by the team's mix (input for the recommendations in the README).
- **Agents.** Agents off target for ≥ 2 consecutive weeks at some point: CPH 17 of 56, AHT 20 of 47 (voice and blended only), CSAT 19 of 56, QA 17 of 56. Still on such a streak in the last week: CPH 7, AHT 12, CSAT 12, QA 8. Off target in all 13 weeks on both CPH and AHT: Brian Ortiz (E1037, Delta), Fernanda Flores (E1030, Cedar) and Manuel Herrera (E1046, Ember); on AHT only: Carlos Acuña (E1043, Ember); on CSAT: Lucía Ortiz (E1018), Alejandro Núñez (E1023) and Julia Cruz (E1012). These are the coaching list the *Period report* tab gives a Team Lead.
- **P2 · Cedar's supervisor change (recovered).** Cedar's days up to 2026-08-12 are attributed to Gloria Inzunza and from 2026-08-13 to Mauricio Elizondo, from the team history. KPIs barely move across the change (CPH 6.24 → 6.13, AHT 474 → 483 s, CSAT 87.6 % → 88.2 %, QA 84.2 → 83.8). The generator plants no performance effect, so the evidence is the correct split by date, not a supervisor effect.

## BQ3 · Speed vs quality

Population (spec §1.1): agents with voice (25 voice, 22 blended) with ≥ 200 calls and ≥ 4 QA evaluations in the period: 47 agents. QA is also compared with the agent's own team average, because Delta's lower QA (P1) would otherwise mix team and speed effects.

| AHT quartile | Agents | AHT | QA | QA vs own team | CSAT |
|---|---|---|---|---|---|
| Q1 fastest | 12 | 390 s | 82.2 | −1.2 | 82.4 % |
| Q2 | 12 | 457 s | 77.3 | −3.1 | 82.1 % |
| Q3 | 11 | 496 s | 84.0 | +1.6 | 88.5 % |
| Q4 slowest | 12 | 557 s | 84.2 | +1.3 | 90.7 % |

| Correlation with AHT (per agent) | Pearson | Spearman |
|---|---|---|
| CSAT % | 0.34 | 0.40 |
| QA score | 0.27 | 0.24 |
| QA vs own team | 0.30 | 0.28 |

**Answer.** Yes, moderately: the two faster quartiles have 82 % CSAT and score 1–3 QA points below their team, while the two slower quartiles have 89–91 % CSAT and score above their team. The relationship is clearer for CSAT than for QA, which rests on 13 evaluations per agent on average (7–16).

**P5 · fast agents (recovered).** The five agents with the lowest AHT average 363 s against 481 s for the rest, with QA 81.0 vs 82.0 and CSAT 82.6 % vs 85.9 %. Four of them are planted "fast" agents and the fifth planted one ranks 7th (checked in `tests/test_analysis.py`). Speed is not always a quality cost: Camila Pérez (E1011, 366 s) has QA 86.0 and CSAT 93 %, while Lucía Ortiz (E1018, 371 s) has QA 74.8 and CSAT 63 %. AHT targets should be read together with CSAT and QA, never alone.

## BQ4 · New hire ramp

Cohort (P4): five agents hired on 2026-07-27 (three voice, two blended), followed for nine weeks. Peers (`D-C03-17`): the other agents of the same team **and** skill in the same ISO week (3–7 agents). Threshold: CPH ≥ 90 % of the peers' median and AHT ≤ 110 % of the peers' AHT.

| Tenure week | 1 | 2 | 3 | 4 | 5 | 6 | 7 | 8 | 9 |
|---|---|---|---|---|---|---|---|---|---|
| CPH, % of peers (median) | 65 | 75 | 82 | 87 | 87 | 89 | 92 | 89 | 93 |
| AHT, % of peers (median) | 158 | 137 | 127 | 117 | 114 | 108 | 112 | 111 | 104 |

| Agent | Team · skill | Peers | First week meeting both | Weeks meeting both | Sustained from week | Week 9: CPH / AHT vs peers |
|---|---|---|---|---|---|---|
| Diana Ortiz (E1056) | Ember · voice | 4 | 2 | 8 of 9 | 2 | 118 % / 87 % |
| Lucía Ríos (E1054) | Cedar · voice | 4 | 5 | 4 of 9 | 8 | 97 % / 104 % |
| Héctor Aguilar (E1052) | Aurora · voice | 6–7 | 7 | 1 of 9 | — | 93 % / 111 % |
| Martín Torres (E1053) | Boreal · blended | 4 | — | 0 | — | 87 % / 104 % |
| Manuel Silva (E1055) | Delta · blended | 3–4 | — | 0 | — | 81 % / 115 % |

**Answer.** About nine weeks for the median new hire. Its AHT is within 110 % of peers in week 6 and again in week 9 (112 % and 111 % in weeks 7–8), and its CPH reaches 90 % of peers in week 7 but dips to 89 % in week 8; week 9 is the first in which both conditions hold. This is consistent with the 6–8 week convergence of handle time planted in the generator. Individual ramps vary: two voice hires sustain both conditions by the end of the period, and the two blended hires, who learn two channels, are not there yet after nine weeks.

**Sensitivity to the thresholds.** The 90 % / 110 % rule is a policy choice, not a measured fact: a margin below the peer median (by definition half of the peers are below the median) with a symmetric 10 % allowance on handle time. A real client would set its own. The table shows how the answer moves with the rule (`figures.json`, `bq4.sensitivity`; same cohort and peers):

| CPH ≥ … of peers · AHT ≤ … of peers | Median new hire: first week meeting both | Hires meeting both in the period | Hires still meeting both in the last week |
|---|---|---|---|
| 80 % · 120 % | 4 | 5 of 5 | 5 of 5 |
| 85 % · 115 % | 5 | 5 of 5 | 4 of 5 |
| **90 % · 110 % (this analysis)** | **9** | **3 of 5** | **2 of 5** |
| 95 % · 105 % | not reached | 2 of 5 | 2 of 5 |
| 100 % · 100 % | not reached | 2 of 5 | 1 of 5 |

The answer is not stable: it is 4–5 weeks under a looser rule and 9 weeks under this one. The jump happens because, in weeks 4–8, the median new hire is always just short on one of the two conditions at 90 % / 110 % (CPH 87–89 % of peers in weeks 4–6 and 8; AHT 112 % and 111 % in weeks 7–8), while the looser rules are met from week 4 or 5 (AHT within 115 % from week 5). Read "about nine weeks" as "about nine weeks under a strict 90 % / 110 % standard"; the shape of the curve (CPH climbing from 65 % to 93 %, AHT falling from 158 % to 104 %) is the more robust finding.

**Caveat.** Peer groups are small (3–7 agents), so one weak peer moves the bar. Ember's voice peers include two agents off target all quarter (E1043, E1046), which is why Diana Ortiz clears it from week 2. For decisions, also check the skill target (`targets` tab), and use a longer horizon than one quarter for the blended hires.

## BQ5 · KPIs with and without the data fixes

The pipeline handles each defect explicitly and reports it in `data_quality.csv` (details in `data_quality.md`). The table shows what a KPI would look like if the defect were ignored, as a manual daily report would do.

| Defect | What the export does | Affected | KPI if ignored | KPI as handled |
|---|---|---|---|---|
| X4 totals rows | A `TOTAL` line at the end of every calls and states file | 93 + 92 rows | AHT 934.6 s · Productive Time 43.0 % | AHT 466.3 s · Productive Time 86.1 % |
| X5 duplicate export | Calls of 2026-07-19 exported twice | 355 rows | That day: 708 calls, CPH 10.34 · period CPH 6.594 | That day: 353 calls, CPH 7.00 · period CPH 6.579 |
| X6 missing export | No ticket file for 2026-08-08 (Saturday) | 22 digital and blended agents | That day CPH 2.02 (a typical Saturday: 6.71); week CPH of those agents 6.86 | Gap reported, never filled; the week reads 7.06 without that day; 11 CSAT responses attributed by name instead of contact |
| X7 new state code | `Coaching` appears from 2026-08-18, not in the catalog | 53.3 h | Productive Time 86.30 % (dropped) or 86.32 % (productive) | 86.13 %: logged, non-productive, reported for a catalog decision |
| X8 reused login | `clara01` passes from E1001 (left 2026-08-03) to E1051 (hired 2026-08-17) | 761 calls, 29 agent-days | The new hire disappears and a former employee keeps working | Resolved by validity dates: E1051 at CPH 4.14 and AHT 675 s, in ramp-up |
| X9 contractor | A login and email not in the roster (2026-08-28 → 2026-09-12) | 188 calls + 260 replies | Interactions without an accountable agent | 0.27 % of interactions without identity, excluded from agent KPIs (AHT 466.29 s vs 466.47 s with them) |
| X2 typed names | CSAT and QA carry names typed by hand (`Last, First`, no accents, upper case, typos) | 20,032 CSAT · 757 QA | Exact text match leaves 17.5 % of CSAT and 18.0 % of QA unassigned | Normalized match leaves 1.9 % and 1.85 % (typos and the contractor), reported and never guessed; QA 82.09 vs 82.12 with the 14 typo evaluations |

Identity coverage after resolution, by source: agent states 99.76 %, calls 99.78 %, ticket events 99.65 %, CSAT 99.69 %, QA 98.15 %.

CSAT attribution: responses go to the agent who handled the surveyed contact; the typed name is only a cross-check. Attributing by name instead would send no response to a different agent, but 383 responses (1.9 %) would be left without an agent, with at most 0.7 points of CSAT change for any agent.

**Answer.** Unresolved identities barely move the KPIs: 0.27 % of interactions lack an agent, and attributing CSAT by name instead of by contact would change no agent's CSAT by more than 0.7 points. The structural defects are what break a manual report. A totals row doubles AHT, a re-exported file inflates one day's CPH by 48 %, a missing file makes a Saturday look 70 % less productive, and a name join without normalization loses almost a fifth of CSAT and QA. The aggregation method matters too: averaging daily AHT adds 11 s (BQ1, P7). **P6 (recovered):** X5, X6, X8 and X9 are each located on the exact planted day and identifier (`tests/test_analysis.py`).

## Limitations

- Synthetic data: parameters are plausible ranges chosen by the author (`data_generation.md` §8). The figures describe the generator; the method (integration, weighting, reconciliation, recovery) is the deliverable.
- One quarter: streaks and ramps are cut at 13 weeks; the scale run (52 weeks) checks volume, not these answers.
- QA has about 13 evaluations per agent per quarter, so agent-level QA comparisons are noisy; use team level or longer periods.
- Correlation is not causation: BQ3 shows association between speed and quality, not that slowing down would raise CSAT.
