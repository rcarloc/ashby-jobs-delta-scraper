import hashlib
import re

import httpx
from apify import Actor

from .ashby import (
    HEADERS,
    apply_delta,
    fetch_ashby_board,
    filter_ashby_jobs,
    parse_ashby_slug,
    utc_now_iso,
)

DEFAULT_COMPANIES = [
    "https://jobs.ashbyhq.com/ramp",
    "https://jobs.ashbyhq.com/perplexity",
    "https://jobs.ashbyhq.com/linear",
]
EVENT = "job"


def _sanitize_store_name(raw: str | None) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9-]", "-", (raw or "").strip()).strip("-")
    return cleaned or "ashby-jobs-delta-state"


def _state_key(slug: str) -> str:
    digest = hashlib.sha256(slug.strip().lower().encode("utf-8")).hexdigest()[:24]
    return f"state-{digest}"


async def run_actor(data: dict | None) -> None:
    cfg = data if isinstance(data, dict) else {}
    raw_companies = cfg.get("companies")
    companies = [str(c).strip() for c in raw_companies if str(c).strip()] if isinstance(raw_companies, list) else []
    if not companies:
        companies = list(DEFAULT_COMPANIES)

    include_desc = bool(cfg.get("includeDescription", False))
    delta_mode = bool(cfg.get("deltaMode", False))
    include_removed = bool(cfg.get("includeRemoved", False))
    now_iso = utc_now_iso()

    kv_store = None
    if delta_mode:
        store_name = _sanitize_store_name(cfg.get("stateStoreName"))
        try:
            kv_store = await Actor.open_key_value_store(name=store_name)
        except Exception as exc:
            Actor.log.warning("Named KV store %r unavailable (%s); falling back to default.", store_name, exc)
            kv_store = await Actor.open_key_value_store()

    manager = Actor.get_charging_manager()

    async with httpx.AsyncClient(headers=HEADERS, timeout=20.0, follow_redirects=True) as client:
        for idx, target in enumerate(companies):
            slug = parse_ashby_slug(target)
            if not slug:
                Actor.log.warning("Invalid Ashby target %r skipped (free)", target)
                continue

            try:
                raw_jobs = await fetch_ashby_board(client, slug, include_desc=include_desc)
            except Exception as exc:
                Actor.log.warning("Ashby fetch failed for %r: %s", slug, exc)
                continue

            if not raw_jobs:
                Actor.log.info("slug=%r returned 0 listed Ashby jobs (free)", slug)
                continue

            filtered = filter_ashby_jobs(raw_jobs, cfg)
            if delta_mode and kv_store is not None:
                skey = _state_key(slug)
                prev_state = await kv_store.get_value(skey)
                rows, new_state = apply_delta(
                    filtered,
                    prev_state=prev_state,
                    now_iso=now_iso,
                    delta_mode=True,
                    include_removed=include_removed,
                )
            else:
                rows = [dict(j, deltaStatus="new", firstSeenAt=now_iso, billable=True) for j in filtered]
                new_state = None

            if not rows:
                Actor.log.info("slug=%r had 0 net-new changes in delta mode (free)", slug)
                continue

            remaining = manager.calculate_max_event_charge_count_within_limit(EVENT)
            if remaining is not None and remaining >= 0:
                kept_rows = []
                billable_kept = 0
                for row in rows:
                    if row.get("billable"):
                        if billable_kept >= remaining:
                            continue
                        billable_kept += 1
                    kept_rows.append(row)
                rows = kept_rows

            if not rows:
                Actor.log.info("Charge budget limit reached on %r", slug)
                break

            billable_count = sum(1 for r in rows if r.get("billable"))
            await Actor.push_data(rows)
            if billable_count > 0:
                receipt = await Actor.charge(event_name=EVENT, count=billable_count, idempotency_key=f"ashby-{idx}")
                if manager.get_pricing_info().is_pay_per_event and receipt.charged_count != billable_count:
                    Actor.log.warning(
                        "Requested charge=%d for %r, confirmed=%d",
                        billable_count,
                        slug,
                        receipt.charged_count,
                    )

            if delta_mode and kv_store is not None and new_state is not None:
                await kv_store.set_value(_state_key(slug), new_state)

            Actor.log.info("slug=%r pushed=%d billable=%d delta=%s", slug, len(rows), billable_count, delta_mode)


async def main() -> None:
    async with Actor:
        data = await Actor.get_input()
        await run_actor(data)


if __name__ == "__main__":
    import asyncio

    asyncio.run(main())
