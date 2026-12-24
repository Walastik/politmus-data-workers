# Mac Mini report: Thu Dec 24, 2026

⚠️ Degraded: 4 of 4 passes ran, 3 step(s) failed.

Covers Dec 23 07:00 to Dec 24 07:00 (CST). Written by dexter-mini at 07:00.

## What got done

| Step | Last 24 hours |
|---|---|
| Bills | 78 bills selected · 78 ok (saved) · 130 intents saved |
| Debates | 17 due · 17 ok |
| Officials' positions | 100 officials selected · 67 extracted · 14 no positions found · 1,814 stances saved · 1 failed |
| Candidates' positions |  |
| Target matching |  |
| Scoring | 4 updated · 4,086 unchanged |

## Backlog

| | Now | Last report | Change |
|---|---:|---:|---:|
| Bills due | 0 | 13 | -13 |
| Officials due | 97 | 106 | -9 |
| Candidates due | 0 | 0 | +0 |

Due means what the next pass would pick up: new, changed, failed and waiting to retry, or older than 30 days.

## Errors

### Database connection (2)

- Bills: Bill classification run failed: (psycopg2.OperationalError) server closed the connection unexpectedly
- Officials' positions: Official positions run failed: (psycopg2.OperationalError) server closed the connection unexpectedly

```bash
Check DATABASE_URL in .env, the proxy's log (tail ~/Library/Logs/politmus/fly-proxy.log) and the database (fly status -a politmus-db-2); the next pass retries.
```

### Other errors (1)

- Debates: (Background on this error at: https://sqlalche.me/e/20/e3q8)

## Passes

| Pass | Took | Code update | Preflight | Bills | Debates | Officials' positions | Candidates' positions | Target matching | Scoring |
|---|---|---|---|---|---|---|---|---|---|
| 02:12 | 5h03m |  |  |  |  | ✅ | ✅ | ✅ | ✅ |
| 07:30 | 4h14m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 13:30 | 2h13m | ✅ | ✅ | ❌ exit 1 | ❌ exit 1 | ❌ exit 1 | ✅ | ✅ | ✅ |
| 19:30 | 4h59m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 01:30 | 5h17m | ✅ | ✅ | ✅ | ✅ | ✅ some items failed | ✅ | ✅ | ✅ |

Code: Now at b5d28d6 Point jobs at the restored database; fewer scheduled runs (#118); Now at fb87583 Stop ingest jobs from blocking each other (#122)

## Machine

- Disk free: 812 GB
- Ollama 0.33.3, loaded now: none
- Code: fb87583 Stop ingest jobs from blocking each other (#122) (2026-12-24)
- Prompts: llm_config.py 1399bd5e56, positions_llm_config.py 32970a4b10
