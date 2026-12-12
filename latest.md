# Mac Mini report: Sat Dec 12, 2026

⚠️ Degraded: 2 of 4 passes ran, 2 step(s) failed.

Covers Dec 11 07:00 to Dec 12 07:00 (CST). Written by dexter-mini at 07:00.

## What got done

| Step | Last 24 hours |
|---|---|
| Bills | 120 bills selected · 120 ok (saved) · 271 intents saved |
| Debates | 21 due · 21 ok |
| Officials' positions | 2 officials selected · 2 blocked |
| Candidates' positions |  |
| Target matching |  |
| Scoring | 1,626 unchanged |

## Backlog

| | Now | Last report | Change |
|---|---:|---:|---:|
| Bills due | 55 | | |
| Officials due | 1 | | |
| Candidates due | 0 | | |

Due means what the next pass would pick up: new, changed, failed and waiting to retry, or older than 30 days.

## Errors

### Database connection (2)

- Preflight (2 passes): Database: OperationalError: (psycopg2.OperationalError) connection to server at "localhost" (::1), port 5433 failed: Connection refused / Is the server running on that host and accepting TCP/IP connections? / connection to server at "localhost" (127.0.0.1), port 5433 failed: Connection refused / Is 

```bash
Check DATABASE_URL in .env and the Fly connection (fly status -a politmus-db-2); the next pass retries.
```

## Passes

| Pass | Took | Code update | Preflight | Bills | Debates | Officials' positions | Candidates' positions | Target matching | Scoring |
|---|---|---|---|---|---|---|---|---|---|
| 07:30 | 0m | ✅ | ❌ exit 1 |  |  |  |  |  |  |
| 13:30 | 0m | ✅ | ❌ exit 1 |  |  |  |  |  |  |
| 19:30 | 1h33m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 01:30 | 1h44m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |

Code: Now at b5d28d6 Point jobs at the restored database; fewer scheduled runs (#118)

## Machine

- Disk free: 813 GB
- Ollama 0.33.3, loaded now: none
- Code: b5d28d6 Point jobs at the restored database; fewer scheduled runs (#118) (2026-12-09)
- Prompts: llm_config.py 1399bd5e56, positions_llm_config.py 32970a4b10
