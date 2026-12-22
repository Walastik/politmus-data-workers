# Mac Mini report: Tue Dec 22, 2026

⚠️ Degraded: 3 of 4 passes ran, 1 step(s) failed.

Covers Dec 21 07:00 to Dec 22 07:00 (CST). Written by dexter-mini at 07:00.

## What got done

| Step | Last 24 hours |
|---|---|
| Bills | 1 bills selected · 1 ok (saved) · 2 intents saved |
| Debates |  |
| Officials' positions | 50 officials selected · 40 extracted · 4 no positions found · 1,422 stances saved · 1 blocked |
| Candidates' positions |  |
| Target matching |  |
| Scoring | 11 updated · 2,432 unchanged |

## Backlog

| | Now | Last report | Change |
|---|---:|---:|---:|
| Bills due | 20 | 0 | +20 |
| Officials due | 105 | 74 | +31 |
| Candidates due | 0 | 0 | +0 |

Due means what the next pass would pick up: new, changed, failed and waiting to retry, or older than 30 days.

## Errors

### Database connection (1)

- Officials' positions: Official positions run failed: (psycopg2.OperationalError) server closed the connection unexpectedly

```bash
Check DATABASE_URL in .env and the Fly connection (fly status -a politmus-db-2); the next pass retries.
```

## Passes

| Pass | Took | Code update | Preflight | Bills | Debates | Officials' positions | Candidates' positions | Target matching | Scoring |
|---|---|---|---|---|---|---|---|---|---|
| 07:30 | 6h30m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 19:30 | 5h53m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 01:30 | 1h47m | ✅ | ✅ | ✅ | ✅ | ❌ exit 1 | ✅ | ✅ | ✅ |

Code: Now at b5d28d6 Point jobs at the restored database; fewer scheduled runs (#118)

## Machine

- Disk free: 812 GB
- Ollama 0.33.3, loaded now: none
- Code: b5d28d6 Point jobs at the restored database; fewer scheduled runs (#118) (2026-12-09)
- Prompts: llm_config.py 1399bd5e56, positions_llm_config.py 32970a4b10
