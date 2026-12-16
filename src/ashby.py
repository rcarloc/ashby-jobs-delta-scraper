import html
import re
from datetime import datetime, timedelta, timezone
from urllib.parse import urlparse

import httpx

HEADERS = {
    "User-Agent": "Mozilla/5.0 (compatible; AshbyJobsDeltaScraper/0.1; +https://apify.com/accommodating_fuel/ashby-jobs-delta-scraper)",
    "Accept": "application/json",
}

_TAG_RE = re.compile(r"<[^>]+>")
_WS_RE = re.compile(r"\s+")


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat().replace("+00:00", "Z")


def strip_html(text: str | None) -> str:
    if not text:
        return ""
    return _WS_RE.sub(" ", _TAG_RE.sub(" ", html.unescape(str(text)))).strip()


def parse_ashby_slug(raw: str) -> str | None:
    val = (raw or "").strip()
    if not val:
        return None
    if "://" not in val and "/" not in val:
        if "." in val:
            return val.split(".", 1)[0].lower()
        return val.lower()

    cand = val if "://" in val else f"https://{val}"
    parsed = urlparse(cand)
    host = (parsed.netloc or "").lower()
    parts = [p for p in (parsed.path or "").split("/") if p]

    if host in ("jobs.ashbyhq.com", "ashbyhq.com") and parts:
        return parts[0]
    if host == "api.ashbyhq.com" and len(parts) >= 3 and parts[1] == "job-board":
        return parts[2]
    if host:
        cleaned = host
        for prefix in ("www.", "jobs.", "careers."):
            if cleaned.startswith(prefix):
                cleaned = cleaned[len(prefix):]
        return cleaned.split(".", 1)[0] or None
    return None


def _num(val) -> float | None:
    if val is None or val == "":
        return None
    try:
        return float(val)
    except (TypeError, ValueError):
        return None


def normalize_ashby_jobs(
    payload: dict, slug: str, include_desc: bool = False, scraped_at: str | None = None
) -> list[dict]:
    jobs = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(jobs, list):
        return []
    now_iso = scraped_at or utc_now_iso()
    out: list[dict] = []

    for raw in jobs:
        if not isinstance(raw, dict) or raw.get("isListed") is False:
            continue
        jid = str(raw.get("id", "")).strip()
        if not jid:
            continue

        comp = raw.get("compensation") or {}
        comp_text = (comp.get("compensationTierSummary") or comp.get("scrapeableCompensationSalarySummary") or "").strip() or None
        smin = smax = scur = None
        has_equity = bool(comp_text and "equity" in comp_text.lower())

        for part in comp.get("summaryComponents") or []:
            if not isinstance(part, dict):
                continue
            label_l = str(part.get("label") or part.get("compensationType") or "").lower()
            if "equity" in label_l:
                has_equity = True
            if smin is None and part.get("minValue") is not None:
                smin = _num(part.get("minValue"))
                smax = _num(part.get("maxValue"))
                scur = part.get("currencyCode")

        sec_locs = []
        for sl in raw.get("secondaryLocations") or []:
            if isinstance(sl, dict) and sl.get("location"):
                sec_locs.append(str(sl["location"]).strip())
            elif isinstance(sl, str) and sl.strip():
                sec_locs.append(sl.strip())

        wp = (raw.get("workplaceType") or "").strip() or None
        loc = (raw.get("location") or "").strip() or None
        is_remote = bool(
            raw.get("isRemote")
            or (wp and "remote" in wp.lower())
            or (loc and "remote" in loc.lower())
        )
        desc_raw = raw.get("descriptionPlain") or raw.get("descriptionHtml") or ""
        desc = strip_html(desc_raw) if include_desc and desc_raw else ""
        job_url = raw.get("jobUrl") or f"https://jobs.ashbyhq.com/{slug}/{jid}"

        out.append({
            "jobKey": f"ashby:{slug}:{jid}",
            "jobId": jid,
            "companySlug": slug,
            "title": (raw.get("title") or "").strip(),
            "department": (raw.get("department") or "").strip() or None,
            "team": (raw.get("team") or "").strip() or None,
            "location": loc,
            "secondaryLocations": sec_locs,
            "isRemote": is_remote,
            "workplaceType": wp,
            "employmentType": (raw.get("employmentType") or "").strip() or None,
            "salaryMin": smin,
            "salaryMax": smax,
            "salaryCurrency": scur,
            "offersEquity": has_equity,
            "compensationText": comp_text,
            "publishedAt": raw.get("publishedAt"),
            "jobUrl": job_url,
            "applyUrl": raw.get("applyUrl") or f"{job_url}/application",
            "descriptionText": desc,
            "deltaStatus": "new",
            "firstSeenAt": now_iso,
            "scrapedAt": now_iso,
            "billable": True,
        })
    return out


async def fetch_ashby_board(client: httpx.AsyncClient, slug: str, include_desc: bool = False) -> list[dict]:
    r = await client.get(f"https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true")
    if r.status_code != 200:
        return []
    try:
        payload = r.json()
    except Exception:
        return []
    return normalize_ashby_jobs(payload, slug, include_desc=include_desc)


def _parse_iso(value: str | None) -> datetime | None:
    if not value or not isinstance(value, str):
        return None
    try:
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        return dt.astimezone(timezone.utc)
    except ValueError:
        return None


def filter_ashby_jobs(jobs: list[dict], cfg: dict, now_dt: datetime | None = None) -> list[dict]:
    title_kw = [str(k).strip().lower() for k in (cfg.get("titleKeywords") or []) if str(k).strip()]
    excl_kw = [str(k).strip().lower() for k in (cfg.get("excludeKeywords") or []) if str(k).strip()]
    dept_kw = [str(k).strip().lower() for k in (cfg.get("departmentKeywords") or []) if str(k).strip()]
    loc_kw = [str(k).strip().lower() for k in (cfg.get("locationKeywords") or []) if str(k).strip()]
    remote_only = bool(cfg.get("remoteOnly", False))
    with_salary_only = bool(cfg.get("withSalaryOnly", False))
    min_sal = float(cfg.get("minSalary") or 0.0)
    days = int(cfg.get("postedWithinDays") or 0)
    cap = int(cfg.get("maxJobsPerCompany") or 50)
    cutoff = (now_dt or datetime.now(timezone.utc)) - timedelta(days=days) if days > 0 else None

    kept: list[dict] = []
    for job in jobs:
        tl = (job.get("title") or "").lower()
        if title_kw and not any(k in tl for k in title_kw):
            continue
        if excl_kw and any(k in tl for k in excl_kw):
            continue
        if remote_only and not job.get("isRemote"):
            continue
        sal_val = job.get("salaryMax") if job.get("salaryMax") is not None else job.get("salaryMin")
        if with_salary_only and (sal_val is None and not job.get("compensationText")):
            continue
        if min_sal > 0 and (sal_val is None or sal_val < min_sal):
            continue
        dt_blob = f"{job.get('department') or ''} {job.get('team') or ''}".lower()
        if dept_kw and not any(k in dt_blob for k in dept_kw):
            continue
        loc_blob = " ".join([job.get("location") or "", *(job.get("secondaryLocations") or [])]).lower()
        if loc_kw and not any(k in loc_blob for k in loc_kw):
            continue
        if cutoff is not None:
            pub_dt = _parse_iso(job.get("publishedAt"))
            if pub_dt is None or pub_dt < cutoff:
                continue
        kept.append(job)
        if len(kept) >= cap:
            break
    return kept


def apply_delta(
    current_jobs: list[dict],
    prev_state: dict | None,
    now_iso: str,
    delta_mode: bool = False,
    include_removed: bool = False,
) -> tuple[list[dict], dict]:
    prev = prev_state if isinstance(prev_state, dict) else {}
    new_state: dict[str, dict] = {}
    out: list[dict] = []
    seen_keys: set[str] = set()

    for job in current_jobs:
        jk = job["jobKey"]
        seen_keys.add(jk)
        old = prev.get(jk)
        if old:
            first_seen = old.get("firstSeenAt") or now_iso
            new_state[jk] = {"firstSeenAt": first_seen, "snapshot": job}
            if not delta_mode:
                row = dict(job)
                row["deltaStatus"] = "existing"
                row["firstSeenAt"] = first_seen
                row["billable"] = True
                out.append(row)
        else:
            row = dict(job)
            row["deltaStatus"] = "new"
            row["firstSeenAt"] = now_iso
            row["billable"] = True
            new_state[jk] = {"firstSeenAt": now_iso, "snapshot": row}
            out.append(row)

    if delta_mode and include_removed:
        for jk, old in prev.items():
            if jk not in seen_keys and isinstance(old, dict):
                snap = dict(old.get("snapshot") or {"jobKey": jk})
                snap["deltaStatus"] = "removed"
                snap["firstSeenAt"] = old.get("firstSeenAt") or now_iso
                snap["scrapedAt"] = now_iso
                snap["billable"] = False
                out.append(snap)

    return out, new_state
