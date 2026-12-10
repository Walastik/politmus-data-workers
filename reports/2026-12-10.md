# Mac Mini report: Thu Dec 10, 2026

⚠️ Degraded: 1 of 4 passes ran, 3 step(s) failed.

Covers Dec 9 07:00 to Dec 10 07:00 (CST). Written by dexter-mini at 07:00.

## What got done

| Step | Last 24 hours |
|---|---|
| Bills | 7 bills selected · 7 ok (saved) · 25 intents saved |
| Debates | 5 due · 5 ok |
| Officials' positions | 1 officials selected · 1 blocked |
| Candidates' positions |  |
| Target matching |  |
| Scoring | 813 unchanged |

## Backlog

| | Now | Last report | Change |
|---|---:|---:|---:|
| Bills due | 0 | | |
| Officials due | 1 | | |
| Candidates due | 0 | | |

Due means what the next pass would pick up: new, changed, failed and waiting to retry, or older than 30 days.

## Errors

### Database connection (3)

- Preflight (3 passes): Database: OperationalError: (psycopg2.OperationalError) connection to server at "localhost" (::1), port 5433 failed: Connection refused / Is the server running on that host and accepting TCP/IP connections? / connection to server at "localhost" (127.0.0.1), port 5433 failed: Connection refused / Is 

```bash
Check DATABASE_URL in .env and the Fly connection (fly status -a politmus-db-2); the next pass retries.
```

## Passes

| Pass | Took | Code update | Preflight | Bills | Debates | Officials' positions | Candidates' positions | Target matching | Scoring |
|---|---|---|---|---|---|---|---|---|---|
| 07:30 | 1m | ✅ | ❌ exit 1 |  |  |  |  |  |  |
| 13:30 | 1m | ✅ | ❌ exit 1 |  |  |  |  |  |  |
| 19:30 | 0m | ✅ | ❌ exit 1 |  |  |  |  |  |  |
| 01:30 | 24m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

Code: Now at e38768a Rescore without filling the database disk (#117); Now at b5d28d6 Point jobs at the restored database; fewer scheduled runs (#118)

## Machine

- Disk free: 812 GB
- Ollama 0.33.3, loaded now: none
- Code: b5d28d6 Point jobs at the restored database; fewer scheduled runs (#118) (2026-12-09)
- Prompts: llm_config.py 1399bd5e56, positions_llm_config.py 32970a4b10
