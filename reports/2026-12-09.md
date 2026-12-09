# Mac Mini report: Wed Dec 9, 2026

❌ 4 pass(es) started and every one stopped at the preflight check.

Covers Dec 8 07:00 to Dec 9 07:00 (CST). Written by dexter-mini at 07:00.

## What got done

Nothing was processed.

## Backlog

Couldn't count what's due (OperationalError: (psycopg2.OperationalError) connection to server at "localhost" (::1), port 5433 failed: Connection refused
	Is the server running on that host and accepting TCP/IP connections?
connection to server at "localhost" (127.0.0.1), port 5433 failed: Connection refused
	Is the server running on that host and accepting TCP/IP connections?

(Background on this error at: https://sqlalche.me/e/20/e3q8)).

## Errors

### Database connection (4)

- Preflight (4 passes): Database: OperationalError: (psycopg2.OperationalError) connection to server at "localhost" (::1), port 5433 failed: Connection refused / Is the server running on that host and accepting TCP/IP connections? / connection to server at "localhost" (127.0.0.1), port 5433 failed: Connection refused / Is 

```bash
Check DATABASE_URL in .env and the Fly connection (fly status -a politmus-db); the next pass retries.
```

## Passes

| Pass | Took | Code update | Preflight | Bills | Debates | Officials' positions | Candidates' positions | Target matching | Scoring |
|---|---|---|---|---|---|---|---|---|---|
| 07:30 | 0m | ✅ | ❌ exit 1 |  |  |  |  |  |  |
| 13:30 | 1m | ✅ | ❌ exit 1 |  |  |  |  |  |  |
| 19:30 | 1m | ✅ | ❌ exit 1 |  |  |  |  |  |  |
| 01:30 | 1m | ✅ | ❌ exit 1 |  |  |  |  |  |  |

Code: Now at e38768a Rescore without filling the database disk (#117)

## Machine

- Disk free: 812 GB
- Ollama 0.33.3, loaded now: none
- Code: e38768a Rescore without filling the database disk (#117) (2026-11-22)
- Prompts: llm_config.py 1399bd5e56, positions_llm_config.py 32970a4b10
