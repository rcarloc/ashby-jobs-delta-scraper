import asyncio
import json
import pathlib
import re
import subprocess
import unittest
from datetime import datetime, timedelta, timezone
from unittest.mock import AsyncMock, patch

import httpx

from src.ashby import (
    apply_delta,
    fetch_ashby_board,
    filter_ashby_jobs,
    normalize_ashby_jobs,
    parse_ashby_slug,
)
from src.main import _sanitize_store_name, _state_key, run_actor

DOCS = pathlib.Path(__file__).resolve().parents[1] / "docs"


class TestAshbyUnits(unittest.TestCase):
    def test_parse_slug(self):
        self.assertEqual(parse_ashby_slug("https://jobs.ashbyhq.com/ramp"), "ramp")
        self.assertEqual(parse_ashby_slug("https://api.ashbyhq.com/posting-api/job-board/perplexity"), "perplexity")
        self.assertEqual(parse_ashby_slug("openai"), "openai")
        self.assertEqual(parse_ashby_slug("linear.app"), "linear")

    def test_normalize_and_filter(self):
        now = datetime(2026, 12, 16, 12, 0, tzinfo=timezone.utc)
        payload = {
            "jobs": [
                {
                    "id": "j1",
                    "title": "Staff Backend Engineer",
                    "department": "Engineering",
                    "team": "Platform",
                    "location": "San Francisco / Remote",
                    "isRemote": True,
                    "isListed": True,
                    "publishedAt": (now - timedelta(days=2)).isoformat().replace("+00:00", "Z"),
                    "compensation": {
                        "compensationTierSummary": "$210K – $280K • Offers Equity",
                        "summaryComponents": [{"minValue": 210000, "maxValue": 280000, "currencyCode": "USD"}],
                    },
                },
                {
                    "id": "j2",
                    "title": "Intern Engineer",
                    "department": "Engineering",
                    "isRemote": False,
                    "isListed": True,
                    "publishedAt": (now - timedelta(days=1)).isoformat().replace("+00:00", "Z"),
                },
                {"id": "j3", "title": "Secret", "isListed": False},
            ]
        }
        jobs = normalize_ashby_jobs(payload, "ramp")
        self.assertEqual(len(jobs), 2)
        self.assertTrue(jobs[0]["offersEquity"])
        self.assertEqual((jobs[0]["salaryMin"], jobs[0]["salaryMax"], jobs[0]["salaryCurrency"]), (210000.0, 280000.0, "USD"))

        kept = filter_ashby_jobs(
            jobs,
            {"withSalaryOnly": True, "minSalary": 200000, "remoteOnly": True, "excludeKeywords": ["intern"], "postedWithinDays": 7},
            now_dt=now,
        )
        self.assertEqual([j["jobId"] for j in kept], ["j1"])

    def test_delta_and_budget(self):
        j1 = {"jobKey": "ashby:ramp:1", "title": "A"}
        j2 = {"jobKey": "ashby:ramp:2", "title": "B"}
        j3 = {"jobKey": "ashby:ramp:3", "title": "C"}
        out1, st1 = apply_delta([j1, j2], None, "2026-12-15T00:00:00Z", delta_mode=True, include_removed=True)
        self.assertEqual(len(out1), 2)
        out2, _ = apply_delta([j1, j3], st1, "2026-12-16T00:00:00Z", delta_mode=True, include_removed=True)
        self.assertEqual({r["jobKey"]: (r["deltaStatus"], r["billable"]) for r in out2}, {
            "ashby:ramp:3": ("new", True),
            "ashby:ramp:2": ("removed", False),
        })

        self.assertEqual(_sanitize_store_name("a/b!"), "a-b")
        self.assertEqual(len(_state_key("ramp")), 30)
        fake_kv = type("KV", (), {"get_value": AsyncMock(return_value=None), "set_value": AsyncMock()})()
        fake_mgr = type("Mgr", (), {
            "calculate_max_event_charge_count_within_limit": lambda self, ev: 1,
            "get_pricing_info": lambda self: type("P", (), {"is_pay_per_event": True})(),
        })()
        pushed, charged = [], []

        async def _push(rows):
            pushed.extend(rows)

        async def _charge(event_name, count, idempotency_key):
            charged.append((event_name, count))
            return type("R", (), {"charged_count": count})()

        with patch("src.main.Actor.get_charging_manager", return_value=fake_mgr), \
             patch("src.main.Actor.open_key_value_store", new=AsyncMock(return_value=fake_kv)), \
             patch("src.main.Actor.push_data", new=_push), \
             patch("src.main.Actor.charge", new=_charge), \
             patch("src.main.fetch_ashby_board", new=AsyncMock(return_value=[j1, j2])):
            asyncio.run(run_actor({"companies": ["ramp"], "deltaMode": True}))
        self.assertEqual(len(pushed), 1)
        self.assertEqual(charged, [("job", 1)])


class TestAshbyDocsAndLive(unittest.TestCase):
    def test_docs_and_node(self):
        for name in ("index.html", "app.js", "robots.txt", "sitemap.xml", "d8f4a92c6b1e4073a5c8f19e2d4b7a63.txt"):
            self.assertTrue((DOCS / name).exists())
        html = (DOCS / "index.html").read_text(encoding="utf-8")
        self.assertIn("28a9e392ba214ce3b0c98f9e4c1db54a", html)
        m = re.search(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)
        json.loads(m.group(1))
        subprocess.run(["node", "--check", str(DOCS / "app.js")], check=True)
        script = (
            "const a = require('./docs/app.js');"
            "if (a.parseAshbySlug('https://jobs.ashbyhq.com/perplexity') !== 'perplexity') process.exit(1);"
            "const rows = a.normalizeJobs({jobs:[{id:'1',title:'Eng, \"Sr\"',isListed:true,compensation:{compensationTierSummary:'$200K Offers Equity',summaryComponents:[{minValue:200000,maxValue:250000,currencyCode:'USD'}]}}]}, 'ramp');"
            "if (!rows[0].offersEquity || rows[0].salaryMin !== 200000 || !a.toCsv(rows).includes('\"Eng, \"\"Sr\"\"\"')) process.exit(2);"
        )
        subprocess.run(["node", "-e", script], cwd=DOCS.parent, check=True)

    def test_live_ashby_boards_with_salary(self):
        async def _run():
            async with httpx.AsyncClient(timeout=20.0, follow_redirects=True) as client:
                r = await fetch_ashby_board(client, "ramp")
                p = await fetch_ashby_board(client, "perplexity")
                return r, p

        r, p = asyncio.run(_run())
        self.assertGreater(len(r), 0)
        self.assertGreater(len(p), 0)
        self.assertTrue(any(j.get("salaryMin") and j["salaryMin"] > 0 for j in r))


if __name__ == "__main__":
    unittest.main()
