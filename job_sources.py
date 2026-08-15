"""Job source layer — the aggregating "crawler" for the job-search bot.

Each source knows how to pull live postings from one provider that *permits*
programmatic access, and normalise them into a single shape the rest of the app
understands. The aggregator fans out across every enabled source, in parallel,
and merges the results.

Why an aggregator and not a scraper of LinkedIn / Indeed / Naukri:
  Those boards forbid scraping in their Terms of Service, sit behind login walls
  and anti-bot protection (Cloudflare, CAPTCHAs), and ban the addresses that try.
  A scraper aimed at them breaks quickly and can get the user's network blocked.
  So the built-in sources are all free, key-less providers that *offer* their
  listings for programmatic use. Adding another source (including a compliant
  crawler for a site that allows it) is just a new `Source` subclass registered
  in `build_default_sources()` — the seam is deliberately small.

Every source degrades gracefully: on any network / parse failure it returns an
empty list, so one dead provider never breaks a search, and if *all* live
sources fail the caller falls back to the bundled snapshot.
"""

import json
import os
import re
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

# How long any single provider request may take.
FETCH_TIMEOUT_SECONDS = 8
_USER_AGENT = "job-search-voicebot/1.0 (+https://github.com/pnbhflaitesting-creator/job-search-and-apply)"

# Companies we can classify by name, so filters like "big 4" or "startup" work.
BIG4 = {
    "deloitte", "pwc", "pricewaterhousecoopers", "ey", "ernst & young",
    "ernst and young", "kpmg",
}
BIG_TECH = {
    "google", "alphabet", "microsoft", "amazon", "amazon web services", "aws",
    "meta", "facebook", "apple", "netflix", "nvidia", "adobe", "salesforce",
    "oracle", "ibm", "sap", "uber", "airbnb", "linkedin", "atlassian",
}
# Large IT services / consulting / enterprise — "MNC" style employers.
ENTERPRISE = {
    "accenture", "cognizant", "capgemini", "infosys", "tcs",
    "tata consultancy services", "wipro", "hcl", "tech mahindra", "mindtree",
    "mphasis", "genpact", "dxc", "cisco", "intel", "qualcomm", "dell",
    "jpmorgan", "goldman sachs", "morgan stanley", "wells fargo", "citi",
    "citigroup", "barclays", "hsbc", "american express", "walmart",
}


def strip_html(text):
    """Turn an HTML job description into readable plain text."""
    if not text:
        return ""
    text = re.sub(r"(?is)<(script|style).*?>.*?</\1>", " ", text)
    text = re.sub(r"(?i)<br\s*/?>", "\n", text)
    text = re.sub(r"(?i)</(p|div|li|h[1-6])>", "\n", text)
    text = re.sub(r"<[^>]+>", " ", text)
    # Collapse HTML entities we actually see, then whitespace.
    entities = {"&amp;": "&", "&lt;": "<", "&gt;": ">", "&quot;": '"',
                "&#39;": "'", "&nbsp;": " ", "&rsquo;": "'", "&mdash;": "—"}
    for k, v in entities.items():
        text = text.replace(k, v)
    text = re.sub(r"[ \t]+", " ", text)
    text = re.sub(r"\n\s*\n\s*", "\n\n", text)
    return text.strip()


def classify_company(name, tags=None):
    """Best-effort company-type label from the company name (+ any tags)."""
    n = (name or "").strip().lower()
    tagset = {t.lower() for t in (tags or [])}
    if n in BIG4:
        return "big4"
    if n in BIG_TECH:
        return "bigtech"
    if n in ENTERPRISE:
        return "enterprise"
    if "startup" in tagset or "start-up" in n or "startup" in n:
        return "startup"
    return "unknown"


def _get_json(url):
    """GET a URL and parse JSON, returning None on any failure."""
    req = urllib.request.Request(url, headers={
        "User-Agent": _USER_AGENT,
        "Accept": "application/json",
    })
    with urllib.request.urlopen(req, timeout=FETCH_TIMEOUT_SECONDS) as resp:
        return json.loads(resp.read().decode("utf-8", errors="replace"))


class Source:
    """Base class. A source turns free-text criteria into normalised jobs."""

    name = "source"
    enabled = True

    def search(self, query, limit=50):
        """Return a list of normalised job dicts (see module docstring)."""
        raise NotImplementedError

    # Shared normalised-record builder so every source emits the same shape.
    def _job(self, *, ext_id, title, company, apply_url, location="",
             remote=False, salary=None, salary_min=None, tags=None,
             description="", posted=None):
        tags = [t for t in (tags or []) if t]
        return {
            "id": f"{self.name}:{ext_id}",
            "title": (title or "").strip(),
            "company": (company or "").strip() or "Unknown",
            "apply_url": apply_url or "",
            "location": (location or "").strip(),
            "remote": bool(remote),
            "salary": salary,
            "salary_min": salary_min,
            "tags": tags,
            "description": strip_html(description)[:4000],
            "posted": posted or "",
            "source": self.name,
            "company_type": classify_company(company, tags),
        }


class RemotiveSource(Source):
    """Remotive — free, key-less remote-jobs API with server-side search.

    https://remotive.com/api/remote-jobs?search=<q>&limit=<n>
    """

    name = "remotive"
    URL = "https://remotive.com/api/remote-jobs"

    def search(self, query, limit=50):
        try:
            qs = urllib.parse.urlencode({"search": query or "", "limit": limit})
            data = _get_json(f"{self.URL}?{qs}")
        except Exception:
            return []
        out = []
        for j in (data or {}).get("jobs", [])[:limit]:
            out.append(self._job(
                ext_id=j.get("id", j.get("url", "")),
                title=j.get("title"),
                company=j.get("company_name"),
                apply_url=j.get("url"),
                location=j.get("candidate_required_location", "Remote"),
                remote=True,
                salary=(j.get("salary") or None),
                tags=j.get("tags"),
                description=j.get("description"),
                posted=j.get("publication_date", ""),
            ))
        return out


class ArbeitnowSource(Source):
    """Arbeitnow — free, key-less job-board API (Europe-heavy, remote + onsite).

    https://www.arbeitnow.com/api/job-board-api  (no server-side search; we
    filter client-side against the query terms.)
    """

    name = "arbeitnow"
    URL = "https://www.arbeitnow.com/api/job-board-api"

    def search(self, query, limit=50):
        try:
            data = _get_json(self.URL)
        except Exception:
            return []
        terms = [t for t in re.split(r"\W+", (query or "").lower()) if len(t) > 2]
        out = []
        for j in (data or {}).get("data", []):
            hay = (f"{j.get('title','')} {' '.join(j.get('tags') or [])} "
                   f"{j.get('description','')}").lower()
            if terms and not any(t in hay for t in terms):
                continue
            out.append(self._job(
                ext_id=j.get("slug", j.get("url", "")),
                title=j.get("title"),
                company=j.get("company_name"),
                apply_url=j.get("url"),
                location=j.get("location", ""),
                remote=bool(j.get("remote")),
                tags=(j.get("tags") or []) + (j.get("job_types") or []),
                description=j.get("description"),
                posted=str(j.get("created_at", "")),
            ))
            if len(out) >= limit:
                break
        return out


class JobicySource(Source):
    """Jobicy — free, key-less remote-jobs API with salary fields.

    https://jobicy.com/api/v2/remote-jobs?count=<n>&tag=<q>
    """

    name = "jobicy"
    URL = "https://jobicy.com/api/v2/remote-jobs"

    def search(self, query, limit=50):
        try:
            qs = urllib.parse.urlencode({"count": min(limit, 50), "tag": query or ""})
            data = _get_json(f"{self.URL}?{qs}")
        except Exception:
            return []
        out = []
        for j in (data or {}).get("jobs", [])[:limit]:
            smin = j.get("annualSalaryMin")
            cur = j.get("salaryCurrency", "USD")
            salary = None
            if smin:
                smax = j.get("annualSalaryMax")
                salary = (f"{cur} {int(smin):,}"
                          + (f"–{int(smax):,}" if smax else "") + " / yr")
            out.append(self._job(
                ext_id=j.get("id", j.get("url", "")),
                title=j.get("jobTitle"),
                company=j.get("companyName"),
                apply_url=j.get("url"),
                location=j.get("jobGeo", "Remote"),
                remote=True,
                salary=salary,
                salary_min=int(smin) if smin else None,
                tags=(j.get("jobTags") or []) + (j.get("jobIndustry") or [])
                     + ([j.get("jobLevel")] if j.get("jobLevel") else []),
                description=j.get("jobDescription") or j.get("jobExcerpt"),
                posted=j.get("pubDate", ""),
            ))
        return out


class AdzunaSource(Source):
    """Adzuna — a job-search aggregator spanning ~20 countries, all sectors,
    remote and onsite, with salary data. Needs a free app_id + app_key.

    Unlike the key-less sources, this one only activates when the credentials
    are present in the environment (ADZUNA_APP_ID / ADZUNA_APP_KEY), so nothing
    breaks when they're absent. Country defaults to India ('in'); override with
    ADZUNA_COUNTRY.

    https://developer.adzuna.com/
    """

    name = "adzuna"
    URL = "https://api.adzuna.com/v1/api/jobs/{country}/search/1"
    # Currency label per Adzuna country code (for a readable salary string).
    _CURRENCY = {"in": "INR", "gb": "GBP", "us": "USD", "au": "AUD",
                 "ca": "CAD", "de": "EUR", "fr": "EUR", "sg": "SGD",
                 "za": "ZAR", "nz": "NZD"}

    def __init__(self, app_id, app_key, country="in"):
        self.app_id = app_id
        self.app_key = app_key
        self.country = (country or "in").lower()
        self.enabled = bool(app_id and app_key)

    def search(self, query, limit=50):
        if not self.enabled:
            return []
        params = {
            "app_id": self.app_id,
            "app_key": self.app_key,
            "results_per_page": min(limit, 50),
            "what": query or "",
            "content-type": "application/json",
        }
        url = (self.URL.format(country=self.country) + "?"
               + urllib.parse.urlencode(params))
        try:
            data = _get_json(url)
        except Exception:
            return []
        cur = self._CURRENCY.get(self.country, "")
        out = []
        for j in (data or {}).get("results", [])[:limit]:
            smin = j.get("salary_min")
            salary = None
            if smin and not j.get("salary_is_predicted") in ("1", 1, True):
                smax = j.get("salary_max")
                salary = (f"{cur} {int(smin):,}"
                          + (f"–{int(smax):,}" if smax and smax != smin else "")
                          + " / yr").strip()
            loc = (j.get("location") or {}).get("display_name", "")
            desc = j.get("description", "")
            remote = "remote" in (loc + " " + desc).lower()
            cat = ((j.get("category") or {}).get("label", ""))
            out.append(self._job(
                ext_id=j.get("id", j.get("redirect_url", "")),
                title=j.get("title"),
                company=(j.get("company") or {}).get("display_name"),
                apply_url=j.get("redirect_url"),
                location=loc,
                remote=remote,
                salary=salary,
                salary_min=int(smin) if smin else None,
                tags=[t for t in [cat, j.get("contract_time"),
                                  j.get("contract_type")] if t],
                description=desc,
                posted=j.get("created", ""),
            ))
        return out


def build_default_sources():
    """The set of sources the aggregator crawls by default.

    Remotive / Jobicy / Arbeitnow are free and need no key. Adzuna is added
    automatically when ADZUNA_APP_ID and ADZUNA_APP_KEY are set in the
    environment — it broadens coverage to Indian + onsite jobs across all
    sectors, with salary data. To add another provider (including a compliant
    crawler for a site that allows it), subclass `Source`, implement `search`,
    and append an instance here.
    """
    sources = [RemotiveSource(), JobicySource(), ArbeitnowSource()]
    app_id = os.environ.get("ADZUNA_APP_ID")
    app_key = os.environ.get("ADZUNA_APP_KEY")
    if app_id and app_key:
        sources.insert(0, AdzunaSource(
            app_id, app_key, country=os.environ.get("ADZUNA_COUNTRY", "in")))
    return sources


class JobAggregator:
    """Fan out a query across every enabled source, in parallel, and merge."""

    def __init__(self, sources=None):
        self.sources = sources if sources is not None else build_default_sources()

    def search(self, query, per_source=50):
        """Return (jobs, sources_used). Empty jobs => caller uses snapshot."""
        active = [s for s in self.sources if s.enabled]
        merged = []
        used = []
        if not active:
            return merged, used
        with ThreadPoolExecutor(max_workers=len(active)) as pool:
            futures = {pool.submit(s.search, query, per_source): s for s in active}
            for fut in as_completed(futures):
                src = futures[fut]
                try:
                    jobs = fut.result()
                except Exception:
                    jobs = []
                if jobs:
                    used.append(src.name)
                    merged.extend(jobs)
        return _dedupe(merged), used


def _dedupe(jobs):
    """Drop duplicate postings (same company + title) across sources."""
    seen = set()
    out = []
    for j in jobs:
        key = (j["company"].lower().strip(), j["title"].lower().strip())
        if key in seen:
            continue
        seen.add(key)
        out.append(j)
    return out
