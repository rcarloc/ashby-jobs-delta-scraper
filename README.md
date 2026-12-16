# Ashby Jobs Scraper & Salary Tracker — New Role Alerts

Scrape public Ashby job boards, extract structured compensation and role metadata, and track new postings with delta mode.

- **Apify Actor:** [accommodating_fuel/ashby-jobs-delta-scraper](https://apify.com/accommodating_fuel/ashby-jobs-delta-scraper)
- **GitHub:** [rcarloc/ashby-jobs-delta-scraper](https://github.com/rcarloc/ashby-jobs-delta-scraper)
- **Live Browser Demo:** [Open demo](https://rcarloc.github.io/ashby-jobs-delta-scraper/)

## Features

- Reads the public AshbyHQ job board API with `includeCompensation=true`.
- Requires **zero login** and **zero proxies**.
- Charges **zero add-on fees** for job descriptions or salary data.
- Extracts structured job, compensation, location, publication, and application details.
- Supports filtered runs, optional plaintext descriptions, and persistent delta tracking.
- Provides flat, predictable pricing.

## Public Ashby API

For an Ashby board slug, the Actor reads:

```text
https://api.ashbyhq.com/posting-api/job-board/{slug}?includeCompensation=true
```

Board URLs are supplied through the `companies` input, for example:

```json
[
  "https://jobs.ashbyhq.com/ramp",
  "https://jobs.ashbyhq.com/perplexity",
  "https://jobs.ashbyhq.com/linear"
]
```

## Input

These are the exact accepted input keys:

| Input | Description | Default |
|---|---|---|
| `companies` | Public Ashby job board URLs | — |
| `titleKeywords` | Keywords used to filter job titles | — |
| `excludeKeywords` | Keywords used to exclude jobs | — |
| `departmentKeywords` | Keywords used to filter departments | — |
| `locationKeywords` | Keywords used to filter locations | — |
| `remoteOnly` | Return only remote jobs | — |
| `minSalary` | Minimum salary filter | — |
| `withSalaryOnly` | Return only jobs containing salary information | — |
| `postedWithinDays` | Limit results to recently published jobs | — |
| `includeDescription` | Include optional plaintext descriptions | — |
| `deltaMode` | Skip unchanged jobs between runs | — |
| `includeRemoved` | Include jobs removed from the board in delta mode | — |
| `stateStoreName` | Persistent state store used for delta tracking | `ashby-jobs-delta-state` |
| `maxJobsPerCompany` | Maximum jobs returned per company | `50` |

### Example input

```json
{
  "companies": [
    "https://jobs.ashbyhq.com/ramp",
    "https://jobs.ashbyhq.com/perplexity",
    "https://jobs.ashbyhq.com/linear"
  ],
  "includeDescription": true,
  "deltaMode": true,
  "includeRemoved": true,
  "stateStoreName": "ashby-jobs-delta-state",
  "maxJobsPerCompany": 50
}
```

## Output fields

Each delivered job can include:

- `salaryMin`
- `salaryMax`
- `salaryCurrency`
- `offersEquity`
- `compensationText`
- `department`
- `team`
- `location`
- `secondaryLocations`
- `isRemote`
- `publishedAt`
- `jobUrl`
- `applyUrl`
- `descriptionText` when descriptions are requested and available

## Delta mode

With `deltaMode=true`, the Actor uses `stateStoreName` to identify changes between runs.

- Unchanged jobs are skipped and cost **$0**.
- Removed jobs included with `includeRemoved=true` cost **$0**.
- The default state store is `ashby-jobs-delta-state`.

## Pricing

Flat PPE pricing is based on delivered jobs:

| Item | Price |
|---|---:|
| Delivered job | $0.0004 |
| 1,000 delivered jobs | $0.40 |
| Actor start | $0 |
| Description add-on | $0 |
| Salary add-on | $0 |
| Unchanged jobs skipped in delta mode | $0 |
| Removed jobs in delta mode with `includeRemoved=true` | $0 |

There are no proxy charges or additional fees for descriptions or salaries.

## Quick API & MCP Integration

### cURL

Run the Actor synchronously and receive dataset items:

```bash
curl -X POST \
  "https://api.apify.com/v2/acts/accommodating_fuel~ashby-jobs-delta-scraper/run-sync-get-dataset-items?token=$APIFY_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{
    "companies": [
      "https://jobs.ashbyhq.com/ramp",
      "https://jobs.ashbyhq.com/perplexity",
      "https://jobs.ashbyhq.com/linear"
    ],
    "includeDescription": true,
    "deltaMode": true,
    "includeRemoved": true,
    "maxJobsPerCompany": 50
  }'
```

### Python with `apify-client`

```python
import os
from apify_client import ApifyClient

client = ApifyClient(os.environ["APIFY_TOKEN"])

run = client.actor(
    "accommodating_fuel/ashby-jobs-delta-scraper"
).call(
    run_input={
        "companies": [
            "https://jobs.ashbyhq.com/ramp",
            "https://jobs.ashbyhq.com/perplexity",
            "https://jobs.ashbyhq.com/linear",
        ],
        "includeDescription": True,
        "deltaMode": True,
        "includeRemoved": True,
    }
)

items = client.dataset(run["defaultDatasetId"]).list_items().items

for item in items:
    print(item)
```

### Apify MCP server

```bash
npx @apify/actors-mcp-server --actors accommodating_fuel/ashby-jobs-delta-scraper
```

## n8n Slack Workflow

Use the included workflow to connect Ashby job results with Slack alerts:

[Open the n8n Ashby high-salary jobs Slack alert workflow](https://github.com/rcarloc/ashby-jobs-delta-scraper/blob/main/n8n/ashby-high-salary-jobs-slack-alert.json)

## Related Delta-Mode Actors

| Actor | Description |
|---|---|
| [ATS Jobs Delta Scraper](https://apify.com/accommodating_fuel/ats-jobs-delta-scraper) | Track changes across ATS job boards. |
| [Shopify Price & Stock Delta Monitor](https://apify.com/accommodating_fuel/shopify-price-stock-delta-monitor) | Monitor Shopify price and stock changes. |
| [App Store Reviews Delta Monitor](https://apify.com/accommodating_fuel/appstore-reviews-delta-monitor) | Track new App Store reviews. |
| [HistDiff](https://apify.com/accommodating_fuel/histdiff) | Compare and identify historical dataset differences. |

## FAQ

1. **Does the Actor require a login?**  
   No. It reads public Ashby job board APIs without authentication.

2. **Are descriptions or salaries charged separately?**  
   No. Both have zero add-on fees.

3. **How much does a run cost?**  
   $0.0004 per delivered job, or $0.40 per 1,000 delivered jobs.

4. **What does delta mode skip?**  
   Unchanged jobs and removed jobs included through `includeRemoved=true` cost $0.
