# Mac Mini report: Sun Dec 6, 2026

⚠️ Degraded: 4 of 4 passes ran, 4 step(s) failed.

Covers Dec 5 07:00 to Dec 6 07:00 (CST). Written by dexter-mini at 07:00.

## What got done

| Step | Last 24 hours |
|---|---|
| Bills | 1 bills selected · 1 ok (saved) · 5 intents saved |
| Debates | 1 due · 1 ok |
| Officials' positions | 3 officials selected · 3 blocked |
| Candidates' positions |  |
| Target matching |  |
| Scoring | 2,439 unchanged |

## Backlog

| | Now | Last report | Change |
|---|---:|---:|---:|
| Bills due | 2 | 0 | +2 |
| Officials due | 1 | 1 | +0 |
| Candidates due | 0 | 0 | +0 |

Due means what the next pass would pick up: new, changed, failed and waiting to retry, or older than 30 days.

## Errors

### Database connection (2)

- Bills: Bill classification run failed: (psycopg2.OperationalError) server closed the connection unexpectedly
- Officials' positions: Official positions run failed: (psycopg2.OperationalError) server closed the connection unexpectedly

```bash
Check DATABASE_URL in .env and the Fly connection (fly status -a politmus-db); the next pass retries.
```

### Other errors (2)

- Debates: (Background on this error at: https://sqlalche.me/e/20/e3q8)
- Scoring: (Background on this error at: https://sqlalche.me/e/20/e3q8)

## Passes

| Pass | Took | Code update | Preflight | Bills | Debates | Officials' positions | Candidates' positions | Target matching | Scoring |
|---|---|---|---|---|---|---|---|---|---|
| 07:30 | 1m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 13:30 | 1m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 19:30 | 5m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 01:30 | 2h49m | ✅ | ✅ | ❌ exit 1 | ❌ exit 1 | ❌ exit 1 | ✅ | ✅ | ❌ exit 1 |

Code: Now at e38768a Rescore without filling the database disk (#117)

## Machine

- Disk free: 812 GB
- Ollama 0.33.3, loaded now: none
- Code: e38768a Rescore without filling the database disk (#117) (2026-11-22)
- Prompts: llm_config.py 1399bd5e56, positions_llm_config.py 32970a4b10
