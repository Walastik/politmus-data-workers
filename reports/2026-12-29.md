# Mac Mini report: Tue Dec 29, 2026

✅ Healthy: 4 of 4 passes ran and every step finished. 1 item(s) failed and will retry on their own.

Covers Dec 28 07:00 to Dec 29 07:00 (CST). Written by dexter-mini at 07:00.

## What got done

| Step | Last 24 hours |
|---|---|
| Bills | 17 bills selected · 17 ok (saved) · 28 intents saved |
| Debates | 3 due · 3 ok |
| Officials' positions | 5 officials selected · 4 blocked · 1 failed |
| Candidates' positions |  |
| Target matching |  |
| Scoring | 3,272 unchanged |

## Backlog

| | Now | Last report | Change |
|---|---:|---:|---:|
| Bills due | 0 | 0 | +0 |
| Officials due | 1 | 1 | +0 |
| Candidates due | 0 | 0 | +0 |

Due means what the next pass would pick up: new, changed, failed and waiting to retry, or older than 30 days.

## Errors

### Model timeouts (1)

- Officials' positions M001225: RuntimeError: chunk 1/18 https://kevinmullin.house.gov/2025/02/04/rep-mullin-fights-back-against-trumps-harmful-policies-chaos/: Ollama did not answer within 900s; raise --timeout (or OFFICIAL_POSITIONS_TIMEOUT_SECONDS) for slower models or --think

Failed items retry on their own (up to 5 attempts). If an id keeps showing up, run this from the repo root:

```bash
for id in M001225; do ./scripts/run_positions.sh --official-id "$id" --force --timeout 3600; done
```

## Passes

| Pass | Took | Code update | Preflight | Bills | Debates | Officials' positions | Candidates' positions | Target matching | Scoring |
|---|---|---|---|---|---|---|---|---|---|
| 07:30 | 1m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 13:30 | 26m | ✅ | ✅ | ✅ | ✅ | ✅ some items failed | ✅ | ✅ | ✅ |
| 19:30 | 31m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 01:30 | 1m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

Code: Now at fb87583 Stop ingest jobs from blocking each other (#122)

## Machine

- Disk free: 812 GB
- Ollama 0.33.3, loaded now: none
- Code: fb87583 Stop ingest jobs from blocking each other (#122) (2026-12-24)
- Prompts: llm_config.py 1399bd5e56, positions_llm_config.py 32970a4b10
