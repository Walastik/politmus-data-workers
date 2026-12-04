# Mac Mini report: Fri Dec 4, 2026

✅ Healthy: 4 of 4 passes ran and every step finished. 2 item(s) failed and will retry on their own.

Covers Dec 3 07:00 to Dec 4 07:00 (CST). Written by dexter-mini at 07:00.

## What got done

| Step | Last 24 hours |
|---|---|
| Bills | 56 bills selected · 54 ok (saved) · 2 failed · 125 intents saved |
| Debates | 7 due · 7 ok |
| Officials' positions | 5 officials selected · 1 extracted · 15 stances saved · 4 blocked |
| Candidates' positions | 3 officials selected · 2 extracted · 25 stances saved |
| Target matching |  |
| Scoring | 3,249 unchanged |

## Backlog

| | Now | Last report | Change |
|---|---:|---:|---:|
| Bills due | 35 | 0 | +35 |
| Officials due | 1 | 2 | -1 |
| Candidates due | 0 | 2 | -2 |

Due means what the next pass would pick up: new, changed, failed and waiting to retry, or older than 30 days.

## Errors

### Answers cut off (2)

- Bills 119-s-3290 (2 passes): TruncatedOutputError: Ollama output was cut off before the JSON ended (attempt 1: cut off at output_tokens=4096, num_predict=4096; attempt 2: cut off at output_tokens=8192, num_predict=8192). Send less text per call or raise --num-predict.

Failed items retry on their own (up to 5 attempts). If an id keeps showing up, run this from the repo root:

```bash
for id in 119-s-3290; do ./scripts/run_classifier.sh --bill-id "$id" --num-predict 8192; done
```

## Passes

| Pass | Took | Code update | Preflight | Bills | Debates | Officials' positions | Candidates' positions | Target matching | Scoring |
|---|---|---|---|---|---|---|---|---|---|
| 07:30 | 14m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 13:30 | 1h47m | ✅ | ✅ | ✅ some items failed | ✅ | ✅ | ✅ | ✅ | ✅ |
| 19:30 | 1m | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ | ✅ |
| 01:30 | 26m | ✅ | ✅ | ✅ some items failed | ✅ | ✅ | ✅ | ✅ | ✅ |

Code: Now at e38768a Rescore without filling the database disk (#117)

## Machine

- Disk free: 812 GB
- Ollama 0.33.3, loaded now: none
- Code: e38768a Rescore without filling the database disk (#117) (2026-11-22)
- Prompts: llm_config.py 1399bd5e56, positions_llm_config.py 32970a4b10
