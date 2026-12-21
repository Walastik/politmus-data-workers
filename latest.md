# Mac Mini report: Mon Dec 21, 2026

⚠️ Degraded: 2 of 4 passes ran, 0 step(s) failed. 6 item(s) failed and will retry on their own.

Covers Dec 20 07:00 to Dec 21 07:00 (CST). Written by dexter-mini at 07:00.

## What got done

| Step | Last 24 hours |
|---|---|
| Bills | 9 bills selected · 9 ok (saved) · 8 intents saved |
| Debates | 20 due · 20 ok |
| Officials' positions | 50 officials selected · 29 extracted · 5 no positions found · 753 stances saved · 1 blocked · 6 failed |
| Candidates' positions |  |
| Target matching |  |
| Scoring | 2 updated · 1,621 unchanged |

## Backlog

| | Now | Last report | Change |
|---|---:|---:|---:|
| Bills due | 0 | 1 | -1 |
| Officials due | 74 | 25 | +49 |
| Candidates due | 0 | 0 | +0 |

Due means what the next pass would pick up: new, changed, failed and waiting to retry, or older than 30 days.

## Errors

### Database connection (6)

- Officials' positions S001221: OperationalError: (psycopg2.OperationalError) server closed the connection unexpectedly
- Officials' positions S001223: OperationalError: (psycopg2.OperationalError) server closed the connection unexpectedly
- Officials' positions S001224: OperationalError: (psycopg2.OperationalError) server closed the connection unexpectedly
- Officials' positions T000478: OperationalError: (psycopg2.OperationalError) server closed the connection unexpectedly
- Officials' positions T000481: OperationalError: (psycopg2.OperationalError) server closed the connection unexpectedly
- Officials' positions T000482: OperationalError: (psycopg2.OperationalError) server closed the connection unexpectedly

```bash
Check DATABASE_URL in .env and the Fly connection (fly status -a politmus-db-2); the next pass retries.
```

## Passes

| Pass | Took | Code update | Preflight | Bills | Debates | Officials' positions | Candidates' positions | Target matching | Scoring |
|---|---|---|---|---|---|---|---|---|---|
| 07:30 | 6h24m | ✅ | ✅ | ✅ | ✅ | ✅ some items failed | ✅ | ✅ | ✅ |
| 19:30 | 7h40m | ✅ | ✅ | ✅ | ✅ | ✅ some items failed | ✅ | ✅ | ✅ |

Code: Now at b5d28d6 Point jobs at the restored database; fewer scheduled runs (#118)

## Machine

- Disk free: 812 GB
- Ollama 0.33.3, loaded now: none
- Code: b5d28d6 Point jobs at the restored database; fewer scheduled runs (#118) (2026-12-09)
- Prompts: llm_config.py 1399bd5e56, positions_llm_config.py 32970a4b10
