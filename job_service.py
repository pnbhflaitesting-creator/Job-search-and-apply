"""Core logic for the job-search voice bot.

Responsibilities:
  * Parse a spoken/typed request into structured criteria (title, experience,
    skills, company-type preference, minimum salary, how many results).
  * Ask the JobAggregator (see job_sources.py) to crawl live sources, falling
    back to the bundled snapshot when nothing is reachable.
  * Score every posting for relevancy (0-100) against the criteria *and* the
    candidate's resume, with a transparent breakdown of where the score comes
    from.
  * Produce structured results and a short spoken summary.

The relevancy score is rule-based and explainable on purpose — the user asked
for a matching score they can trust, not a black box.
"""

import json
import os
import re

from job_sources import JobAggregator

DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
SNAPSHOT_PATH = os.path.join(DATA_DIR, "jobs_snapshot.json")
SKILLS_PATH = os.path.join(DATA_DIR, "skills.json")

# Company-type preference vocabulary: how a person might *say* each type.
COMPANY_TYPE_SYNONYMS = {
    "startup": ["startup", "start up", "start-up", "early stage", "unicorn"],
    "big4": ["big 4", "big four", "big4", "consulting firm",
             "deloitte", "pwc", "kpmg", "ernst", "ey "],
    "bigtech": ["big tech", "bigtech", "faang", "maang", "product company",
                "product based", "product-based"],
    "enterprise": ["mnc", "enterprise", "service based", "service-based",
                   "it services", "large company", "corporate"],
}
COMPANY_TYPE_LABELS = {
    "startup": "startup", "big4": "Big 4", "bigtech": "big tech",
    "enterprise": "enterprise / MNC", "unknown": "other",
}

# Common role words, so "software engineer", "data scientist" etc. parse well.
ROLE_HINTS = [
    "software engineer", "software developer", "full stack developer",
    "full stack engineer", "frontend engineer", "front end engineer",
    "backend engineer", "back end engineer", "data scientist", "data analyst",
    "data engineer", "machine learning engineer", "ml engineer", "ai engineer",
    "nlp engineer", "devops engineer", "site reliability engineer", "sre",
    "product manager", "project manager", "business analyst", "cloud architect",
    "solutions architect", "android developer", "ios developer",
    "mobile developer", "qa engineer", "test engineer", "security analyst",
    "cybersecurity analyst", "ux designer", "ui designer", "product designer",
    "developer", "engineer", "analyst", "designer", "manager", "architect",
    "scientist",
]

_NUMBER_WORDS = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6,
                 "seven": 7, "eight": 8, "nine": 9, "ten": 10, "fifteen": 15,
                 "twenty": 20, "twenty five": 25, "thirty": 30, "fifty": 50}

# Words that carry no signal when comparing a desired title to a job title.
_TITLE_STOP = {"senior", "sr", "junior", "jr", "lead", "staff", "principal",
               "i", "ii", "iii", "of", "the", "a", "an", "and", "for", "in",
               "to", "with", "at", "on"}

_YEARS_RE = re.compile(r"(\d{1,2})\s*\+?\s*(?:years?|yrs?)", re.I)


class JobService:
    def __init__(self, snapshot_path=SNAPSHOT_PATH, skills_path=SKILLS_PATH,
                 aggregator=None):
        with open(snapshot_path, "r", encoding="utf-8") as f:
            self.snapshot = json.load(f)["jobs"]
        with open(skills_path, "r", encoding="utf-8") as f:
            self.skill_vocab = json.load(f)["skills"]
        self.aggregator = aggregator if aggregator is not None else JobAggregator()

    # ------------------------------------------------------------------ parse
    def parse_query(self, text, resume_skills=None, resume_years=None):
        """Turn the spoken/typed request into structured criteria.

        resume_skills / resume_years, when provided, are folded in so the
        criteria reflect the resume too (e.g. skills the user didn't say aloud).
        """
        raw = text or ""
        t = " " + raw.lower().strip() + " "

        # --- Title / role ---
        title = None
        for hint in ROLE_HINTS:  # ROLE_HINTS is longest-first for specificity
            if hint in t:
                title = hint
                break
        # Honour an explicit "... for a <role>" / "as a <role>" phrasing.
        m = re.search(r"\b(?:for|as|of)\s+(?:an?\s+)?([a-z][a-z /+.#-]{2,40}?)"
                      r"(?:\s+(?:role|position|job|jobs|with|having|in|at|who|that))",
                      t)
        if m and not title:
            title = m.group(1).strip()

        # --- Experience (years) ---
        years = None
        ym = _YEARS_RE.search(t)
        if ym and 0 < int(ym.group(1)) <= 45:
            years = int(ym.group(1))
        elif re.search(r"\b(fresher|entry level|entry-level|graduate|no experience)\b", t):
            years = 0
        if years is None and resume_years is not None:
            years = resume_years

        # --- Skills (from what they said + resume) ---
        spoken_skills = self._skills_in(raw)
        skills = list(dict.fromkeys(spoken_skills + list(resume_skills or [])))

        # --- Company-type preference ---
        company_type = None
        for canonical, syns in COMPANY_TYPE_SYNONYMS.items():
            if any(s in t for s in syns):
                company_type = canonical
                break

        # --- Minimum salary ---
        min_salary = self._parse_salary(t)

        # --- Remote preference ---
        remote_only = bool(re.search(r"\bremote\b|\bwork from home\b|\bwfh\b", t))

        # --- How many results ---
        limit = 10
        m = re.search(r"(?:top|show|give me|list)\s+(\d+)", t)
        if m:
            limit = int(m.group(1))
        else:
            m = re.search(r"(?:top|show|give me|list)\s+(" +
                          "|".join(_NUMBER_WORDS) + r")\b", t)
            if m:
                limit = _NUMBER_WORDS[m.group(1)]
        limit = max(1, min(limit, 50))

        return {
            "title": title,
            "years": years,
            "skills": skills,
            "company_type": company_type,
            "min_salary": min_salary,
            "remote_only": remote_only,
            "limit": limit,
        }

    def _skills_in(self, text):
        """Skills from the vocabulary that appear in `text`."""
        if not text:
            return []
        low = " " + text.lower() + " "
        found = []
        for skill in self.skill_vocab:
            s = skill.lower()
            if re.search(r"[^\w+#]", s) or not s[-1].isalnum():
                if s in low:
                    found.append(skill.strip())
            elif re.search(r"\b" + re.escape(s) + r"\b", low):
                found.append(skill.strip())
        return list(dict.fromkeys(found))

    @staticmethod
    def _parse_salary(t):
        """Parse a minimum salary like '20 lakh', '1.5 crore', '120k', '90000'."""
        # Indian formats: lakh / lpa / crore.
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:lakh|lakhs|lpa|l\b)", t)
        if m:
            return int(float(m.group(1)) * 100000)
        m = re.search(r"(\d+(?:\.\d+)?)\s*(?:crore|cr)\b", t)
        if m:
            return int(float(m.group(1)) * 10000000)
        # Western: 120k / $120,000 / 90000.
        m = re.search(r"\$?\s*(\d+(?:\.\d+)?)\s*k\b", t)
        if m:
            return int(float(m.group(1)) * 1000)
        m = re.search(r"(?:salary|package|ctc|above|over|at least|minimum)\D{0,12}"
                      r"(\d[\d,]{3,})", t)
        if m:
            return int(m.group(1).replace(",", ""))
        return None

    # ---------------------------------------------------------------- search
    def search(self, parsed, live=True):
        """Fetch jobs (live crawl or snapshot) and score them for relevancy."""
        query = self._build_source_query(parsed)

        jobs, sources_used = ([], [])
        if live:
            jobs, sources_used = self.aggregator.search(query, per_source=50)

        if jobs:
            source = "live"
        else:
            jobs = self._snapshot_jobs()
            source = "snapshot"
            sources_used = ["snapshot"]

        scored = []
        for job in jobs:
            score, breakdown, matched = self._score(job, parsed)
            job = dict(job)
            job["score"] = score
            job["score_breakdown"] = breakdown
            job["matched_skills"] = matched
            job["company_type_label"] = COMPANY_TYPE_LABELS.get(
                job.get("company_type", "unknown"), "other")
            scored.append(job)

        scored.sort(key=lambda j: j["score"], reverse=True)
        return {
            "source": source,
            "sources_used": sources_used,
            "count_considered": len(scored),
            "results": scored[:parsed["limit"]],
        }

    def _build_source_query(self, parsed):
        """A compact keyword string to hand the live sources."""
        bits = []
        if parsed["title"]:
            bits.append(parsed["title"])
        bits.extend(parsed["skills"][:4])
        return " ".join(bits).strip() or "software"

    def _snapshot_jobs(self):
        """Normalise snapshot rows to the same shape sources emit."""
        out = []
        for j in self.snapshot:
            out.append({
                "id": "snapshot:" + j["company"] + ":" + j["title"],
                "title": j["title"], "company": j["company"],
                "apply_url": j.get("apply_url", ""),
                "location": j.get("location", ""), "remote": j.get("remote", False),
                "salary": j.get("salary"), "salary_min": j.get("salary_min"),
                "tags": j.get("tags", []), "description": j.get("description", ""),
                "posted": j.get("as_of", ""), "source": "snapshot",
                "company_type": j.get("company_type", "unknown"),
            })
        return out

    # ------------------------------------------------------------- scoring
    def _score(self, job, parsed):
        """Relevancy 0-100 with a transparent, weighted breakdown.

        Weights: title 40, skills 35, experience 12, plus company-type (8) and
        salary (5) preference points when the user asked for them. The result is
        normalised to 0-100 so it reads as a percentage match.
        """
        haystack = (job["title"] + " " + " ".join(job.get("tags", [])) + " "
                    + job.get("description", "")).lower()

        # --- Title (weight 40) ---
        title_w = 40
        if parsed["title"]:
            want = [w for w in re.split(r"[^\w+#]+", parsed["title"].lower())
                    if w and w not in _TITLE_STOP]
            jt = job["title"].lower()
            if want:
                hits = sum(1 for w in want if w in jt)
                title_score = title_w * (hits / len(want))
                # Reward the whole phrase appearing verbatim.
                if parsed["title"].lower() in jt:
                    title_score = title_w
            else:
                title_score = title_w * 0.5
        else:
            title_score = title_w * 0.5  # no stated title => neutral

        # --- Skills (weight 35) ---
        skill_w = 35
        user_skills = parsed["skills"]
        matched = [s for s in user_skills if s.lower() in haystack]
        if user_skills:
            target = min(len(user_skills), 6)  # matching ~6 skills maxes it out
            skill_score = skill_w * min(1.0, len(matched) / target)
        else:
            skill_score = skill_w * 0.4  # no skills given => mild neutral

        # --- Experience (weight 12) ---
        exp_w = 12
        job_min = self._job_min_years(haystack)
        if parsed["years"] is not None and job_min is not None:
            if parsed["years"] >= job_min:
                exp_score = exp_w
            else:
                gap = job_min - parsed["years"]
                exp_score = max(0.0, exp_w * (1 - gap / 5.0))
        else:
            exp_score = exp_w * 0.6  # unknown on either side => partial credit

        # --- Company-type preference (bonus up to 8) ---
        ct_w = 8
        if parsed["company_type"]:
            ct_score = ct_w if job.get("company_type") == parsed["company_type"] else 0
        else:
            ct_score = ct_w * 0.5  # no preference => neutral half

        # --- Salary preference (bonus up to 5) ---
        sal_w = 5
        if parsed["min_salary"]:
            jmin = job.get("salary_min")
            if jmin is None:
                sal_score = sal_w * 0.4  # unknown salary => partial
            elif jmin >= parsed["min_salary"]:
                sal_score = sal_w
            else:
                sal_score = 0
        else:
            sal_score = sal_w * 0.5

        total = title_score + skill_score + exp_score + ct_score + sal_score
        max_total = title_w + skill_w + exp_w + ct_w + sal_w  # = 100
        score = round(100 * total / max_total)

        breakdown = {
            "title": round(title_score, 1),
            "skills": round(skill_score, 1),
            "experience": round(exp_score, 1),
            "company_type": round(ct_score, 1),
            "salary": round(sal_score, 1),
        }
        return score, breakdown, matched

    @staticmethod
    def _job_min_years(haystack):
        vals = [int(m) for m in _YEARS_RE.findall(haystack) if 0 < int(m) <= 30]
        return min(vals) if vals else None

    # ------------------------------------------------------------- speech
    def build_spoken_summary(self, parsed, searched):
        results = searched["results"]
        role = parsed["title"] or "matching"
        if not results:
            return (f"Sorry, I couldn't find any {role} jobs right now. "
                    "Try a different title, or add the skills you've worked on.")

        n = len(results)
        src = ("live listings" if searched["source"] == "live"
               else "sample listings, since live sources weren't reachable")
        pref = ""
        if parsed["company_type"]:
            pref += f" at {COMPANY_TYPE_LABELS[parsed['company_type']]} companies"
        lead = (f"I found {n} {role} job{'s' if n != 1 else ''}{pref}, "
                f"ranked by how well they match, using {src}. ")

        top = results[0]
        parts = [f"The best match is {top['title']} at {top['company']}, "
                 f"scoring {top['score']} percent."]
        if top.get("matched_skills"):
            parts.append("It matches your skills in "
                         + ", ".join(top["matched_skills"][:4]) + ".")
        if n > 1:
            second = results[1]
            parts.append(f"Next is {second['title']} at {second['company']} "
                         f"at {second['score']} percent.")
        parts.append("I've put the full list with company links and match "
                     "scores in the results, ready to download as an Excel sheet.")
        return lead + " ".join(parts)
