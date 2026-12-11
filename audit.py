#!/usr/bin/env python3
"""
Audit of a model's skill tags on 50 job descriptions.

Inputs (the two files supplied with the task; read from ./data if present, else the parent folder):
    ../job-descriptions-tagged.csv   jd_id,title,company,description,model_tags
    ../skill-list.csv                skill

Outputs (written next to this script):
    labels.csv        one row per model tag + one row per missed skill
    jd_summary.csv    one row per job description
    summary.csv       headline metrics, with numerators/denominators
    sensitivity.csv   four policy variants (normalised/exact x nice/required)
    patterns.csv      the three failure patterns, counts and examples
    labels.xlsx       all of the above as sheets

Rules (fixed before scoring; see write-up):
  R1  A tag must map 1:1 to one of the 54 skills, after an explicit alias map.
  R2  Correct = valid vocabulary AND named in the JD as required or nice-to-have.
  R3  Wrong   = not in vocabulary (P1) or in vocabulary but never named (P2).
  R4  Missing = named as REQUIRED with no tag (P3). Missing nice-to-have is not a defect.
  R5  "Good communication matters in this team" is boilerplate, never evidence.
  R6  Clause grammar defines level:
        required: "who knows", "comfortable with", "You will use ... every day", "Required:"
        nice:     "Bonus if you have used", "Nice to have:", "... is a plus, not a must"
"""

from __future__ import annotations

import csv
import re
from collections import Counter
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
SRC = HERE / "data" if (HERE / "data" / "skill-list.csv").exists() else HERE.parent

# ---------------------------------------------------------------- vocabulary

ALIASES = {
    "Node": "Node.js",
    "Excel": "Microsoft Excel",
    "JS": "JavaScript",
    "Postgres": "PostgreSQL",
    "API": "REST APIs",
    "ML": "Machine Learning",
    "Social Media": "Social Media Marketing",
    "Financial Modeling": "Financial Modelling",  # US spelling -> list spelling
}

with open(SRC / "skill-list.csv", newline="", encoding="utf-8") as fh:
    SKILLS = [r["skill"].strip() for r in csv.DictReader(fh)]
CANON = {s.casefold(): s for s in SKILLS}  # case-insensitive lookup, list spelling kept


def canonical(tag: str) -> str | None:
    """Return the skill-list spelling for a tag, or None if unmappable."""
    t = re.sub(r"\s+", " ", tag).strip()
    if t.casefold() in CANON:
        return CANON[t.casefold()]
    if t in ALIASES:
        return ALIASES[t]
    return None


# ---------------------------------------------------------------- JD parsing

REQ_PREFIX = re.compile(
    r"^(We need someone who knows|You must be comfortable with|You will use|Required:)\s*"
)
NICE_PREFIX = re.compile(r"^(Bonus if you have used|Nice to have:)\s*")
NICE_SUFFIX = re.compile(r"\s+is a plus, not a must\.?$")
REQ_SUFFIX = re.compile(r"\s+every day\.?$")

REQ_CUE = re.compile(r"(who knows|comfortable with|You will use|Required:)")
NICE_CUE = re.compile(r"(Bonus if you have used|Nice to have:|is a plus, not a must)")


def sentences(text: str) -> list[str]:
    """Split on sentence ends. Deliberately NOT on every '.', so Node.js survives."""
    return [s.strip() for s in re.split(r"(?<=\.)\s+", text) if s.strip()]


def split_items(chunk: str) -> list[str]:
    return [p.strip().rstrip(".") for p in re.split(r",\s*|\s+and\s+", chunk) if p.strip()]


def parse_jd(description: str):
    """Return (required, nice) as ordered lists of (as_written, canonical, clause)."""
    required, nice = [], []
    for s in sentences(description):
        if REQ_CUE.search(s):
            body = REQ_SUFFIX.sub("", REQ_PREFIX.sub("", s)).strip()
            for item in split_items(body):
                required.append((item, canonical(item) or item, s))
        elif NICE_CUE.search(s):
            body = NICE_SUFFIX.sub("", NICE_PREFIX.sub("", s)).strip()
            for item in split_items(body):
                nice.append((item, canonical(item) or item, s))
    # required wins if a skill appears in both bands
    req_c = {c for _, c, _ in required}
    nice = [n for n in nice if n[1] not in req_c]
    return required, nice


# ---------------------------------------------------------------- scoring

rows = list(csv.DictReader(open(SRC / "job-descriptions-tagged.csv", newline="", encoding="utf-8")))

label_rows, jd_rows = [], []
pattern_rows = {"P1": [], "P2": [], "P3": []}
missed_nice_rows = []
tot = dict(tags=0, correct=0, wrong=0, p1=0, p2=0,
           req=0, req_cov=0, req_miss=0, nice=0, nice_cov=0, nice_miss=0,
           exact=0, drift=0, clean=0, any_error=0, jd_fp=0, jd_miss=0)

for jd in rows:
    jd_id = jd["jd_id"].strip()
    title = jd["title"].strip()
    tags = [t.strip() for t in jd["model_tags"].split(";") if t.strip()]
    required, nice = parse_jd(jd["description"])

    req_c = [c for _, c, _ in required]
    nice_c = [c for _, c, _ in nice]
    req_ev = {c: (w, s) for w, c, s in required}
    nice_ev = {c: (w, s) for w, c, s in nice}

    tag_c = [canonical(t) for t in tags]
    tag_set = {c for c in tag_c if c}

    n_correct = n_wrong = 0
    ok_tags, bad_tags = [], []
    for raw, can in zip(tags, tag_c):
        exact = raw.casefold() in CANON
        if can is None:
            verdict, pattern, level, evidence = "wrong_not_in_vocabulary", "P1", "n/a", ""
            reason = "Not one of the 54 skills, so it can never match a student tag."
        elif can not in req_c and can not in nice_c:
            verdict, pattern, level, evidence = "wrong_unsupported", "P2", "n/a", ""
            reason = "Valid skill, but never named in this description."
        else:
            verdict, pattern = "correct", ""
            level = "required" if can in req_c else "nice"
            evidence = (req_ev if level == "required" else nice_ev)[can][1]
            reason = (f"Named as {level}." if exact
                      else f"Named as {level}; spelling normalised from '{raw}' to '{can}'.")
        if verdict == "correct":
            n_correct += 1
            ok_tags.append(raw)
        else:
            n_wrong += 1
            bad_tags.append(raw)
            pattern_rows[pattern].append((jd_id, raw))
        label_rows.append(dict(
            jd_id=jd_id, title=title, item_type="model_tag", model_tag=raw,
            canonical_skill=can or "", in_vocabulary="Y" if can else "N",
            exact_list_spelling="Y" if exact else "N",
            level=level, evidence_quote=evidence, verdict=verdict,
            pattern=pattern, reason=reason,
        ))

    # omissions
    miss_req = [c for c in req_c if c not in tag_set]
    miss_nice = [c for c in nice_c if c not in tag_set]
    for c in miss_req:
        w, s = req_ev[c]
        label_rows.append(dict(
            jd_id=jd_id, title=title, item_type="missing_skill", model_tag="",
            canonical_skill=c, in_vocabulary="Y", exact_list_spelling="Y",
            level="required", evidence_quote=s, verdict="missed_required",
            pattern="P3", reason="Named as required, but no tag carries it.",
        ))
        pattern_rows["P3"].append((jd_id, c))
    for c in miss_nice:
        w, s = nice_ev[c]
        label_rows.append(dict(
            jd_id=jd_id, title=title, item_type="missing_skill", model_tag="",
            canonical_skill=c, in_vocabulary="Y", exact_list_spelling="Y",
            level="nice", evidence_quote=s, verdict="missed_nice",
            pattern="", reason="Nice-to-have omitted; recorded, not counted as a defect.",
        ))
        missed_nice_rows.append((jd_id, c))

    # per-JD
    prec = n_correct / len(tags) if tags else None
    rec = (len(req_c) - len(miss_req)) / len(req_c) if req_c else None
    clean = (n_wrong == 0 and not miss_req)
    jd_rows.append(dict(
        jd_id=jd_id, title=title, n_tags=len(tags), n_correct=n_correct,
        n_wrong=n_wrong, n_missed_required=len(miss_req), n_missed_nice=len(miss_nice),
        n_required=len(req_c), n_nice=len(nice_c),
        tag_precision=round(prec, 4) if prec is not None else "",
        required_recall=round(rec, 4) if rec is not None else "",
        fully_correct="Y" if clean else "N",
        tags_right="; ".join(ok_tags),
        tags_wrong="; ".join(bad_tags),
        skills_missing_required="; ".join(miss_req),
        skills_missing_nice="; ".join(miss_nice),
    ))

    # totals
    tot["tags"] += len(tags)
    tot["correct"] += n_correct
    tot["wrong"] += n_wrong
    tot["p1"] += sum(1 for r in label_rows if r["jd_id"] == jd_id and r["pattern"] == "P1")
    tot["p2"] += sum(1 for r in label_rows if r["jd_id"] == jd_id and r["pattern"] == "P2")
    tot["req"] += len(req_c)
    tot["req_cov"] += len(req_c) - len(miss_req)
    tot["req_miss"] += len(miss_req)
    tot["nice"] += len(nice_c)
    tot["nice_cov"] += len(nice_c) - len(miss_nice)
    tot["nice_miss"] += len(miss_nice)
    tot["exact"] += sum(1 for r in label_rows if r["jd_id"] == jd_id
                        and r["item_type"] == "model_tag" and r["exact_list_spelling"] == "Y")
    tot["drift"] += sum(1 for r in label_rows if r["jd_id"] == jd_id
                        and r["item_type"] == "model_tag"
                        and r["in_vocabulary"] == "Y" and r["exact_list_spelling"] == "N")
    tot["clean"] += 1 if clean else 0
    tot["any_error"] += 0 if clean else 1
    tot["jd_fp"] += 1 if n_wrong else 0
    tot["jd_miss"] += 1 if miss_req else 0

# ---------------------------------------------------------------- sensitivity

POLICIES = {}
for normalise in (True, False):
    for include_nice in (True, False):
        c = w = mr = 0
        for jd in rows:
            tags = [t.strip() for t in jd["model_tags"].split(";") if t.strip()]
            required, nice = parse_jd(jd["description"])
            req_c = {x for _, x, _ in required}
            nice_c = {x for _, x, _ in nice}
            tc = [canonical(t) if normalise else t for t in tags]
            ts = {x for x in tc if x}
            ok = lambda x: x in req_c or (include_nice and x in nice_c)  # noqa: E731
            c += sum(1 for x in tc if x and ok(x))
            w += len(tags) - sum(1 for x in tc if x and ok(x))
            mr += sum(1 for x in req_c if x not in ts)
        POLICIES[(normalise, include_nice)] = (c, w, mr)

sens_rows = []
for (normalise, include_nice), (c, w, mr) in POLICIES.items():
    sens_rows.append(dict(
        policy=("normalised" if normalise else "exact string") + " / " +
               ("nice-to-have included" if include_nice else "required only"),
        correct=c, wrong=w,
        precision=f"{c / tot['tags']:.3f}",
        required_missed=mr,
        required_recall=f"{(tot['req'] - mr) / tot['req']:.3f}",
    ))

# ---------------------------------------------------------------- summary

def row(metric, value, num="", den="", rule=""):
    return dict(metric=metric, value=value, numerator=num, denominator=den, rule=rule)


summary = [
    row("job descriptions", len(rows), len(rows), "", ""),
    row("model tags emitted", tot["tags"], tot["tags"], "", "one row per tag in model_tags"),
    row("tags per JD (mean)", round(tot["tags"] / len(rows), 2), tot["tags"], len(rows), ""),
    row("correct tags", tot["correct"], tot["correct"], tot["tags"], "R1+R2"),
    row("wrong tags", tot["wrong"], tot["wrong"], tot["tags"], "R3"),
    row("  wrong: not in vocabulary (P1)", tot["p1"], tot["p1"], tot["wrong"], "R3"),
    row("  wrong: not named in JD (P2)", tot["p2"], tot["p2"], tot["wrong"], "R3"),
    row("tag precision", f"{tot['correct'] / tot['tags']:.3f}", tot["correct"], tot["tags"], "correct / emitted"),
    row("required skill mentions", tot["req"], tot["req"], "", "R6"),
    row("required mentions covered", tot["req_cov"], tot["req_cov"], tot["req"], ""),
    row("required mentions missed (P3)", tot["req_miss"], tot["req_miss"], tot["req"], "R4"),
    row("required recall", f"{tot['req_cov'] / tot['req']:.3f}", tot["req_cov"], tot["req"], ""),
    row("nice-to-have mentions", tot["nice"], tot["nice"], "", "R6"),
    row("nice-to-have mentions covered", tot["nice_cov"], tot["nice_cov"], tot["nice"], ""),
    row("nice-to-have mentions missed (not a defect)", tot["nice_miss"], tot["nice_miss"], tot["nice"], "R4"),
    row("JDs with a fully correct tag set", tot["clean"], tot["clean"], len(rows), "no wrong tag, no missed required"),
    row("JDs with >=1 wrong tag", tot["jd_fp"], tot["jd_fp"], len(rows), ""),
    row("JDs with >=1 missed required skill", tot["jd_miss"], tot["jd_miss"], len(rows), ""),
    row("JDs with >=1 error of any kind", tot["any_error"], tot["any_error"], len(rows), ""),
    row("in-vocabulary tags using non-list spelling (drift)", tot["drift"], tot["drift"], tot["tags"],
        "R1 alias map; exact-string policy in sensitivity"),
]

# ---------------------------------------------------------------- patterns

pat_rows = []
for code, name in [("P1", "Not in the controlled vocabulary"),
                   ("P2", "In vocabulary but never named"),
                   ("P3", "Required skill omitted")]:
    hits = pattern_rows[code]
    jds = sorted({j for j, _ in hits})
    ex = "; ".join(f"{j}:{t}" for j, t in hits[:6])
    pat_rows.append(dict(pattern=code, name=name, count=len(hits), jd_count=len(jds),
                         examples=ex, all_jd_ids=", ".join(jds)))

# ---------------------------------------------------------------- write

labels = pd.DataFrame(label_rows)
jd_summary = pd.DataFrame(jd_rows)
by_jd = jd_summary[["jd_id", "title", "tags_right", "tags_wrong",
                    "skills_missing_required", "skills_missing_nice"]]
summary_df = pd.DataFrame(summary)
sens_df = pd.DataFrame(sens_rows)
patterns_df = pd.DataFrame(pat_rows)
guide_df = pd.DataFrame([
    ("Purpose", "Audit of a skill-tagging model on 50 synthetic job descriptions: 200 tags against a 54-skill list."),
    ("Start with", "Sheet by_jd = per description, tags judged right, wrong, and missing. Sheet summary = headline metrics."),
    ("R1 vocabulary", "A tag must map 1:1 to one of the 54 skills. Aliases used: Node=Node.js, Excel=Microsoft Excel, "
                      "JS=JavaScript, Postgres=PostgreSQL, API=REST APIs, ML=Machine Learning, "
                      "Social Media=Social Media Marketing, Financial Modeling=Financial Modelling."),
    ("R2 evidence", "Correct = valid vocabulary AND the description names it. Required clauses: who knows, comfortable with, "
                    "You will use ... every day, Required:. Nice clauses: Bonus if you have used, Nice to have:, is a plus, not a must."),
    ("R3 wrong", "Wrong = not in the vocabulary (P1), or in the vocabulary but never named in that JD (P2)."),
    ("R4 missing", "Missing = named as required with no tag (P3). A missing nice-to-have is recorded but is not a defect; "
                   "a correctly named nice-to-have tag is still correct."),
    ("R5 boilerplate", "'Good communication matters in this team' appears in all 50 JDs and is never evidence. "
                       "'Written English' counts only when a clause lists it."),
    ("R6 level", "The clause that names a skill decides required vs nice. If a skill appears in both, required wins."),
    ("Verdicts", "correct; wrong_not_in_vocabulary; wrong_unsupported; missed_required; missed_nice."),
    ("Patterns", "P1 not in controlled vocabulary; P2 in vocabulary but never named; P3 required skill omitted."),
    ("labels columns", "jd_id, title, item_type (model_tag|missing_skill), model_tag, canonical_skill, in_vocabulary, "
                       "exact_list_spelling, level (required|nice|n/a), evidence_quote, verdict, pattern, reason."),
    ("by_jd columns", "jd_id, title, tags_right, tags_wrong, skills_missing_required, skills_missing_nice."),
    ("summary columns", "metric, value, numerator, denominator, rule. Every headline number is traceable to labels.csv."),
    ("sensitivity", "Four policies: normalised or exact string x nice-to-have included or required only."),
    ("Reproduce", "Run 'python3 audit.py' in this folder. It rewrites every output and asserts that summary reconciles to labels.csv."),
])
guide_df.columns = ["item", "detail"]
vocab_df = pd.DataFrame({"skill": SKILLS, "alias_in_data": [""] * len(SKILLS)})
for a, c in ALIASES.items():
    vocab_df.loc[vocab_df["skill"] == c, "alias_in_data"] = a

labels.to_csv(HERE / "labels.csv", index=False)
jd_summary.to_csv(HERE / "jd_summary.csv", index=False)
by_jd.to_csv(HERE / "by_jd.csv", index=False)
summary_df.to_csv(HERE / "summary.csv", index=False)
sens_df.to_csv(HERE / "sensitivity.csv", index=False)
patterns_df.to_csv(HERE / "patterns.csv", index=False)

with pd.ExcelWriter(HERE / "labels.xlsx", engine="xlsxwriter") as xl:
    by_jd.to_excel(xl, sheet_name="by_jd", index=False)
    labels.to_excel(xl, sheet_name="labels", index=False)
    jd_summary.to_excel(xl, sheet_name="jd_summary", index=False)
    summary_df.to_excel(xl, sheet_name="summary", index=False)
    sens_df.to_excel(xl, sheet_name="sensitivity", index=False)
    patterns_df.to_excel(xl, sheet_name="patterns", index=False)
    vocab_df.to_excel(xl, sheet_name="vocabulary", index=False)
    guide_df.to_excel(xl, sheet_name="guide", index=False)
    for name, frame in [("by_jd", by_jd), ("labels", labels),
                        ("jd_summary", jd_summary),
                        ("summary", summary_df), ("sensitivity", sens_df),
                        ("patterns", patterns_df), ("vocabulary", vocab_df),
                        ("guide", guide_df)]:
        ws = xl.sheets[name]
        ws.freeze_panes(1, 0)
        ws.autofilter(0, 0, len(frame), len(frame.columns) - 1)
        for i, col in enumerate(frame.columns):
            width = max(12, min(60, int(frame[col].astype(str).str.len().max() or 12) + 2, 60))
            ws.set_column(i, i, min(width, 60))

# ---------------------------------------------------------------- self-check

back = pd.read_csv(HERE / "labels.csv", keep_default_na=False)
tag_back = back[back["item_type"] == "model_tag"]
assert len(tag_back) == tot["tags"], (len(tag_back), tot["tags"])
assert (tag_back["verdict"] == "correct").sum() == tot["correct"]
assert (tag_back["pattern"] == "P1").sum() == tot["p1"]
assert (tag_back["pattern"] == "P2").sum() == tot["p2"]
assert (back["verdict"] == "missed_required").sum() == tot["req_miss"]
assert (back["verdict"] == "missed_nice").sum() == tot["nice_miss"]
assert tot["exact"] + tot["drift"] + tot["p1"] == tot["tags"]

# ---------------------------------------------------------------- audit print

print(f"tags={tot['tags']} correct={tot['correct']} wrong={tot['wrong']} "
      f"(P1={tot['p1']} P2={tot['p2']}) | required={tot['req']} missed={tot['req_miss']} "
      f"| nice={tot['nice']} missed={tot['nice_miss']} | clean JDs={tot['clean']}/{len(rows)}")
print()
for r in jd_rows:
    print(f"{r['jd_id']}  tags={r['n_tags']} ok={r['n_correct']} bad={r['n_wrong']} "
          f"missReq={r['n_missed_required']} missNice={r['n_missed_nice']}  {r['title']}")
print()
print(patterns_df.to_string(index=False))
