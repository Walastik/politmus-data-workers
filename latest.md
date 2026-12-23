# Mac Mini report: Wed Dec 23, 2026

⚠️ Degraded: 4 of 4 passes ran, 1 step(s) failed.

Covers Dec 22 07:00 to Dec 23 07:00 (CST). Written by dexter-mini at 07:00.

## What got done

| Step | Last 24 hours |
|---|---|
| Bills | 20 bills selected · 20 ok (saved) · 41 intents saved |
| Debates | 2 due · 2 ok |
| Officials' positions | 75 officials selected · 46 extracted · 6 no positions found · 1,302 stances saved |
| Candidates' positions |  |
| Target matching |  |
| Scoring | 108 updated · 2,341 unchanged |

## Backlog

| | Now | Last report | Change |
|---|---:|---:|---:|
| Bills due | 13 | 20 | -7 |
| Officials due | 106 | 105 | +1 |
| Candidates due | 0 | 0 | +0 |

Due means what the next pass would pick up: new, changed, failed and waiting to retry, or older than 30 days.

## Errors

### Database connection (1)

- Bills: Bill classification run failed: (psycopg2.OperationalError) server closed the connection unexpectedly

```bash
Check DATABASE_URL in .env and the Fly connection (fly status -a politmus-db-2); the next pass retries.
```

## Passes

| Pass | Took | Code update | Preflight | Bills | Debates | Officials' positions | Candidates' positions | Target matching | Scoring |
|---|---|---|---|---|---|---|---|---|---|
| 07:30 | 5h23m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 13:30 | 4h36m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 19:30 | 3h57m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 01:30 | 42m | ✅ | ✅ | ❌ exit 1 | ✅ |  |  |  |  |

Code: Now at b5d28d6 Point jobs at the restored database; fewer scheduled runs (#118)

## Machine

- Disk free: 812 GB
- Ollama 0.33.3, loaded now: qwen3.6:27b
- Code: b5d28d6 Point jobs at the restored database; fewer scheduled runs (#118) (2026-12-09)
- Prompts: llm_config.py 1399bd5e56, positions_llm_config.py 32970a4b10
