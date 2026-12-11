# Skill-tag audit — 50 job descriptions

Work sample for the InsiderOne AI/ML intern role. No name, college or photo appears anywhere in this
folder, per the brief.

**Start here: [`writeup.pdf`](writeup.pdf)** — one page. The full audit is in [`labels.xlsx`](labels.xlsx), and
every number is reproducible with [`audit.py`](audit.py).

**Headline:** 172/200 tags correct (86.0%), 152/177 required skills tagged (85.9%), 14/50 descriptions clean.

## What is here

| File | What it contains |
|---|---|
| [`writeup.pdf`](writeup.pdf) | The one-page write-up: check, numbers, three failure patterns, first fix. |
| [`labels.xlsx`](labels.xlsx) | Workbook with 8 sheets: `by_jd`, `labels`, `jd_summary`, `summary`, `sensitivity`, `patterns`, `vocabulary`, `guide`. |
| [`labels.csv`](labels.csv) | One row per model tag (200) and per missed skill (55): verdict, rule, evidence quote, reason, pattern. |
| [`by_jd.csv`](by_jd.csv) | Per description: tags judged right, tags wrong, skills missing (required and nice). |
| [`jd_summary.csv`](jd_summary.csv) | Per description counts, tag precision, required recall, clean flag. |
| [`summary.csv`](summary.csv) | Headline metrics with numerator, denominator and the rule applied. |
| [`sensitivity.csv`](sensitivity.csv) | Four scoring policies: normalised/exact string × nice-to-have included/required only. |
| [`patterns.csv`](patterns.csv) | P1/P2/P3 counts, example `jd_id`s and the full JD list per pattern. |
| [`audit.py`](audit.py) | Rebuilds every output above from the two supplied CSVs. |
| `data/` | The two supplied inputs (`job-descriptions-tagged.csv`, `skill-list.csv`). |

## Reproduce

```bash
python3 audit.py
```

Requires `pandas` and `xlsxwriter`. The script prints a 50-row audit, rewrites every output, then reads
`labels.csv` back and asserts that the summary counts reconcile to the label rows.

## Tool use

`audit.py` and the first draft of the write-up were produced with an AI assistant under my direction.
The six rules were fixed before scoring, every label row carries the evidence quote it was judged on, and
`audit.py` re-derives and asserts the headline totals from `labels.csv`.

## Rules used (fixed before scoring)

- **R1 vocabulary** — a tag must map 1:1 to one of the 54 skills, after an explicit alias map
  (`Node→Node.js`, `Excel→Microsoft Excel`, `JS→JavaScript`, `Postgres→PostgreSQL`, `API→REST APIs`,
  `ML→Machine Learning`, `Social Media→Social Media Marketing`, `Financial Modeling→Financial Modelling`).
- **R2 evidence** — the description must name that skill, as required or nice-to-have. Required clauses:
  "who knows", "comfortable with", "You will use … every day", "Required:". Nice clauses:
  "Bonus if you have used", "Nice to have:", "… is a plus, not a must".
- **R3 wrong** — not in the vocabulary (P1), or in the vocabulary but never named in that JD (P2).
- **R4 missing** — named as required with no tag (P3). A missing nice-to-have is recorded but is not a
  defect; a correctly named nice-to-have tag is still correct.
- **R5 boilerplate** — "Good communication matters in this team" is identical in all 50 JDs and is never
  evidence. "Written English" counts only when a clause lists it.
- **R6 clause grammar** — the clause that names a skill decides whether it is required or nice.

## Headline numbers

- 200 tags across 50 JDs; **172 correct = 86.0%**; 28 wrong (16 P1 + 12 P2).
- 177 required mentions; 152 tagged; **25 missed = 85.9% recall**.
- 50 nice-to-have mentions; 20 tagged; 30 omitted, none counted as defects.
- **14/50 descriptions fully correct**; 36/50 have at least one error.
- 18 in-vocabulary tags use a non-list spelling; under exact-string scoring precision is 77.0%.

## Design notes

- `labels.csv` is long format so every summary number can be recomputed from it.
- `exact_list_spelling` is kept separate from `in_vocabulary`: synonym drift is a mechanical defect, not a
  semantic one, and the sensitivity sheet shows both readings.
- Evidence quotes are the full clause, so each verdict can be checked by eye.
