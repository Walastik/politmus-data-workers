# Mac Mini report: Sun Dec 20, 2026

⚠️ Degraded: 4 of 4 passes ran, 5 step(s) failed. 1 item(s) failed and will retry on their own.

Covers Dec 19 07:00 to Dec 20 07:00 (CST). Written by dexter-mini at 07:00.

## What got done

| Step | Last 24 hours |
|---|---|
| Bills | 64 bills selected · 64 ok (saved) · 180 intents saved |
| Debates | 1 due · 1 ok |
| Officials' positions | 86 officials selected · 43 extracted · 10 no positions found · 1,255 stances saved · 3 blocked · 1 failed |
| Candidates' positions |  |
| Target matching |  |
| Scoring | 6 updated · 2,434 unchanged |

## Backlog

| | Now | Last report | Change |
|---|---:|---:|---:|
| Bills due | 1 | 54 | -53 |
| Officials due | 25 | 8 | +17 |
| Candidates due | 0 | 0 | +0 |

Due means what the next pass would pick up: new, changed, failed and waiting to retry, or older than 30 days.

## Errors

### Database connection (5)

- Officials' positions O000176: OperationalError: (psycopg2.OperationalError) server closed the connection unexpectedly
- Candidates' positions: Official positions run failed: (psycopg2.OperationalError) server closed the connection unexpectedly
- Target matching: Target matching failed: OperationalError: (psycopg2.OperationalError) server closed the connection unexpectedly
- Bills: Bill classification run failed: (psycopg2.OperationalError) server closed the connection unexpectedly
- Officials' positions: accountability rescore failed: OperationalError: (psycopg2.errors.DeadlockDetected) deadlock detected

```bash
Check DATABASE_URL in .env and the Fly connection (fly status -a politmus-db-2); the next pass retries.
```

### Other errors (2)

- Scoring: (Background on this error at: https://sqlalche.me/e/20/e3q8)
- Debates: (Background on this error at: https://sqlalche.me/e/20/e3q8)

## Passes

| Pass | Took | Code update | Preflight | Bills | Debates | Officials' positions | Candidates' positions | Target matching | Scoring |
|---|---|---|---|---|---|---|---|---|---|
| 07:30 | 5h49m | ✅ | ✅ | ✅ | ✅ | ✅ some items failed | ✅ | ✅ | ✅ |
| 13:30 | 2h39m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 19:30 | 4h08m | ✅ | ✅ | ✅ | ✅ | ✅ | ❌ exit 1 | ❌ exit 1 | ❌ exit 1 |
| 01:30 | 5h06m | ✅ | ✅ | ❌ exit 1 | ❌ exit 1 | ✅ | ✅ | ✅ | ✅ |

Code: Now at b5d28d6 Point jobs at the restored database; fewer scheduled runs (#118)

## Machine

- Disk free: 812 GB
- Ollama 0.33.3, loaded now: none
- Code: b5d28d6 Point jobs at the restored database; fewer scheduled runs (#118) (2026-12-09)
- Prompts: llm_config.py 1399bd5e56, positions_llm_config.py 32970a4b10
