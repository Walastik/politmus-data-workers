# Mac Mini report: Tue Dec 8, 2026

⚠️ Degraded: 3 of 4 passes ran, 1 step(s) failed.

Covers Dec 7 07:00 to Dec 8 07:00 (CST). Written by dexter-mini at 07:00.

## What got done

| Step | Last 24 hours |
|---|---|
| Bills | 31 bills selected · 31 ok (saved) · 87 intents saved |
| Debates | 4 due · 4 ok |
| Officials' positions | 3 officials selected · 3 blocked |
| Candidates' positions |  |
| Target matching |  |
| Scoring | 2,439 unchanged |

## Backlog

Couldn't count what's due (OperationalError: (psycopg2.OperationalError) connection to server at "localhost" (::1), port 5433 failed: Connection refused
	Is the server running on that host and accepting TCP/IP connections?
connection to server at "localhost" (127.0.0.1), port 5433 failed: Connection refused
	Is the server running on that host and accepting TCP/IP connections?

(Background on this error at: https://sqlalche.me/e/20/e3q8)).

## Errors

### Database connection (1)

- Preflight: Database: OperationalError: (psycopg2.OperationalError) connection to server at "localhost" (::1), port 5433 failed: Connection refused / Is the server running on that host and accepting TCP/IP connections? / connection to server at "localhost" (127.0.0.1), port 5433 failed: Connection refused / Is 

```bash
Check DATABASE_URL in .env and the Fly connection (fly status -a politmus-db); the next pass retries.
```

## Passes

| Pass | Took | Code update | Preflight | Bills | Debates | Officials' positions | Candidates' positions | Target matching | Scoring |
|---|---|---|---|---|---|---|---|---|---|
| 07:30 | 2m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 13:30 | 1m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 19:30 | 1h00m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 01:30 | 2m | ✅ | ❌ exit 1 |  |  |  |  |  |  |

Code: Now at e38768a Rescore without filling the database disk (#117)

## Machine

- Disk free: 812 GB
- Ollama 0.33.3, loaded now: none
- Code: e38768a Rescore without filling the database disk (#117) (2026-11-22)
- Prompts: llm_config.py 1399bd5e56, positions_llm_config.py 32970a4b10
