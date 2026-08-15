# 🎙️ Job Search Voice Bot

Speak (or type) the job you want — the role, your experience, the skills you've
worked on, and optional preferences like **startup vs Big 4** or a **minimum
salary** — attach your **resume**, and the bot returns matching job postings
**ranked by a relevancy score**, each with a **company apply-link**, ready to
**download as an Excel sheet**.

> *"Find me senior data scientist jobs with 5 years experience in Python and
> machine learning, at a startup, above 20 lakh."*

The answer is shown as scored cards **and** read back to you.

---

## What it does

- **Voice in / voice out** — browser Web Speech API (Chrome / Edge). Typed input
  works everywhere as a fallback; answers are still read aloud.
- **Resume upload (PDF / DOCX / TXT)** — the bot extracts your skills and years
  of experience and folds them into the match score, so results reflect what's
  actually on your resume, not only what you said.
- **Relevancy score (0–100)** — transparent and rule-based, with a *"Why this
  score?"* breakdown per job (title, skills, experience, company type, salary).
- **Filters from natural language** — company type (**startup / Big 4 / big tech
  / enterprise-MNC**), **minimum salary** (understands `20 lakh`, `1.5 crore`,
  `120k`), **remote**, and **how many** results.
- **Excel export** — one click downloads `job_matches.xlsx` with rank, score,
  title, company, type, location, salary, matched skills, and a **clickable
  Apply link** per row.

---

## Where the jobs come from (and why not a LinkedIn scraper)

Jobs are **aggregated live** from free, **key-less** sources that *permit*
programmatic access:

| Source | Key? | Notes |
|---|---|---|
| [Remotive](https://remotive.com/) | none | Remote jobs, server-side search |
| [Jobicy](https://jobicy.com/) | none | Remote jobs, includes salary fields |
| [Arbeitnow](https://www.arbeitnow.com/) | none | Remote + onsite, Europe-heavy |
| [Adzuna](https://developer.adzuna.com/) | free key | ~20 countries incl. **India**, all sectors, **onsite + remote**, salary data. Off unless keys are set (see below). |

A crawler pointed at **LinkedIn / Indeed / Naukri** is deliberately **not**
included: those sites forbid scraping in their Terms, sit behind login walls and
anti-bot protection, and ban the addresses that try — a bot built on them breaks
quickly and can get your own network blocked. The sources above give you real
postings with real apply-links, legally.

**Adding a source** is intentionally small: subclass `Source` in
`job_sources.py`, implement `search()`, and register it in
`build_default_sources()`. That's the seam for any provider that offers an API
or feed (including a compliant crawler for a site that allows it).

When no live source is reachable (offline / sandboxed network), the bot falls
back to a **bundled sample set** (`data/jobs_snapshot.json`) so it always works —
each card / row is labelled with its source so you know which you're seeing.

---

## How the relevancy score works

Each posting is scored out of 100, weighted:

| Component | Max | How |
|---|---:|---|
| **Title** | 40 | Overlap between the role you asked for and the job title (full-phrase match scores full) |
| **Skills** | 35 | How many of your skills (spoken **+** resume) appear in the job; ~6 matches maxes it |
| **Experience** | 12 | Your years vs. the minimum the posting asks for |
| **Company type** | 8 | Bonus when the employer matches your startup / Big 4 / etc. preference |
| **Salary** | 5 | Bonus when the posting meets your minimum |

It's an explainable estimate, not a guarantee — the *"Why this score?"* toggle
shows exactly where each job's points came from.

---

## Run it

```bash
cd job-search-and-apply
python3 -m venv .venv && source .venv/bin/activate   # optional but recommended
pip install -r requirements.txt
python app.py
```

Open **http://localhost:5000** in Chrome or Edge, tap the 🎤 mic, and describe
the job you want. (Microphone access requires `localhost` or HTTPS — both fine.)

### Enable Adzuna (optional, recommended for India / onsite jobs)

The three default sources need no setup but skew remote/tech. To also pull
**Indian and onsite jobs across all sectors, with salary data**, add free
Adzuna credentials from [developer.adzuna.com](https://developer.adzuna.com/):

```bash
cp .env.example .env      # then edit .env and paste your app_id + app_key
```

`.env` is git-ignored, so your keys never get committed. The Adzuna source
switches on automatically when the keys are present (`ADZUNA_COUNTRY` defaults to
`in` for India) — check `GET /api/health` to confirm it's listed under
`sources`. No keys? The app just uses the other sources.

---

## Project layout

```
job-search-and-apply/
├── app.py                    # Flask app: /api/search, /api/export, /api/health
├── job_service.py            # query parsing, relevancy scoring, spoken summary
├── job_sources.py            # the aggregating "crawler": pluggable live sources
├── resume_parser.py          # extract text / skills / years from an upload
├── excel_export.py           # build the downloadable .xlsx (openpyxl)
├── data/
│   ├── jobs_snapshot.json     # bundled sample postings (offline fallback)
│   └── skills.json            # skill vocabulary for extraction + matching
├── templates/index.html      # single-page voice UI + resume upload
├── static/style.css
├── static/app.js             # Web Speech API, upload, rendering, Excel download
├── requirements.txt
└── README.md
```

## API

`POST /api/search` — multipart form (`q`, optional `resume` file, `live`) or JSON
(`{"q": ..., "live": "1"}`). Returns parsed criteria, scored `results`, and the
`spoken` summary.

`POST /api/export` — JSON `{"results": [...], "query": "..."}` → `job_matches.xlsx`.

`GET /api/health` — liveness, source list, and snapshot size.

---

## Disclaimer

Relevancy scores are a transparent estimate to help you prioritise, not a
guarantee of fit. Job data from third-party sources may be incomplete or stale —
**always confirm the opening on the company's own site before applying.**
