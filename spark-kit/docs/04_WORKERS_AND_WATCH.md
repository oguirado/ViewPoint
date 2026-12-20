# 04 · Vision workers, the watch, one-command recovery

Goal: run the automation continuously, see that it works, and bring everything back in under two minutes after a failure.
Previous: [03 Automate a website](03_AUTOMATE_A_WEBSITE.md) · Next: [05 Failures](05_FAILURES.md)

## 1. The model endpoint (provider-neutral)

The worker needs any **OpenAI-compatible chat-completions endpoint** that accepts an image and a forced function call (`tool_choice` naming one function). Set it in `kit.env`:

| Key | Meaning |
|---|---|
| `VPKIT_LLM_BASE_URL` | e.g. `http://127.0.0.1:8000/v1`: a local vLLM server on the Spark, or a loopback gateway to a remote model |
| `VPKIT_LLM_MODEL` | The model name the endpoint expects |
| `VPKIT_LLM_KEY_FILE` | A 0600 file holding one line, the key. **No file = keyless endpoint.** The tools read it at runtime and never print or log it |
| `VPKIT_LLM_REASONING_EFFORT` | Optional (`low`, `medium`, …): sent as `chat_template_kwargs.reasoning_effort`, the way vLLM servers take it. Leave empty for endpoints that do not use it |

Every call sends the full capsule screenshot and the recent commit subjects to that endpoint. A local server on the Spark keeps them on the machine; a remote endpoint receives them, so use HTTPS there.

What we measured on 2026-12-20 (a vision model served through a loopback gateway; one 1280×900 PNG plus a ~4k-token prompt per call):

| Setting | Decision time |
|---|---|
| Low effort | p50 2.5 s |
| Medium effort | p50 6.5 s |
| High effort, free mode (live, about 200 calls) | p50 4.6–6.2 s, p95 about 21 s, max 57 s |
| First call on a freshly started backend | 33–36 s (vision warm-up for a new image size, plus a cold prefix cache) |
| Local vision model on the Spark itself (vLLM, effort low, ~12.8 tok/s per stream) | 12–18 s, valid tool call; 2 workers in parallel is the sweet spot |

**Call policy.** Each call times out after `CALL_TIMEOUT_S` (60 s in `gemini_task_agent.py`). There are 5 attempts in total, with waits of 10, 20, 30 and 40 s between them. Each failed attempt writes a `waiting_on_endpoint` line to `run.out`. After the fifth the worker exits with rc 3 `GATEWAY_UNAVAILABLE`, and the watch reports it. For a slow local model, raise `CALL_TIMEOUT_S` (≥120 s at low effort, ≥300 s at medium). A malformed answer is not fatal: the loop refuses it and asks again.

Lesson: with 180 s timeouts, a backend that had silently disappeared looked like a worker that was merely thinking, for more than 15 minutes.

**Hosted notebook backends get cut without warning.** We lost four runtimes in one day (after 3.3 h, 0.5 h, 0.9 h and 13 min). For unattended runs, a model served on the Spark itself is slower but stays up.

## 2. Run workers

```bash
source tools/_env.sh                                # $VPKIT_* in this shell
tools/start_gemini_agent.sh gemini-1               # detached; prints {"pid", "log", "stop"}
tools/start_gemini_agent.sh gemini-2 --model other-model
touch "$VPKIT_RUN/gemini-1/STOP"                    # clean stop: at once between rounds, else after the current round's delivery
```
- Continuous by default: unlimited rounds and steps.
- One worker per profile: the start script refuses a second one without touching the live worker's files (`ALREADY_RUNNING`), and the worker holds a lock. `run.pid` holds the right PID, even under `setsid`.
- If the endpoint or the site is down mid-round, the round cannot finish, so `STOP` waits. Stop at once with `kill $(cat $VPKIT_RUN/gemini-1/run.pid)`.
- To stop at once: `kill <pid from run.pid>`. **Kill by recorded PID only.** Never `pkill -f <pattern>`: it also matched and killed the controlling AI's own shell twice.
- **Resume a round** that is already running, for example after a human solved a CAPTCHA:
  ```bash
  tools/start_gemini_agent.sh gemini-1 --resume-phase sent_a --order P1234 --round-start 2026-12-20T13:42:53Z
  ```
  The stop notification and the worker's last output line carry the exact resume command. Phases are `start`, `sent_a` and `sent_b`.

### What to look at
| Signal | Where |
|---|---|
| Live screen | `python3 -I tools/gemini_task.py --profile gemini-1 view` → URL |
| Each decision | `tail -f $VPKIT_RUN/gemini-1/agent.jsonl` |
| Endpoint trouble | `grep waiting_on_endpoint $VPKIT_RUN/gemini-1/run.out` |
| Every paste | `$VPKIT_RUN/clipboard.log` (time, display, owner PID, bytes) |
| Results (example) | `gh api "repos/$VPKIT_DELIVERY_REPO/commits?sha=$VPKIT_DELIVERY_BRANCH" --jq '.[].commit.message'` |

Typical round in the example: claim, then delivery within 5–15 min. Most of that is Gemini working; the worker waits with `look`.

**Gemini keeps running server-side after a capsule dies.** Orders sent just before a capsule death were still delivered minutes later. Expect late deliveries; do not resend them.

### Warm-up (optional)
If `$VPKIT_RUN/eval/one.json` exists (one labelled real frame, format in [03](03_AUTOMATE_A_WEBSITE.md) §3), `recover_all.sh` sends one throwaway call per worker before starting them. That way the first real step does not pay the backend's warm-up.

## 3. The watch

```bash
watch/vigia.sh                                      # one check → $VPKIT_RUN/vigia/STATUS.md (+ vigia.log)
setsid nohup watch/vigia_loop.sh 30 gemini-1 gemini-2 >/dev/null 2>&1 &   # every 30 min; PID in $VPKIT_RUN/vigia.pid
setsid nohup watch/capsule_watch.sh >/dev/null 2>&1 &   # 1 s recorder → $VPKIT_RUN/capsule_watch.log
```
`vigia.sh` checks:
- ViewPoint;
- each capsule (viewer URL);
- each worker (PID, last step, idle minutes);
- the endpoint (a `waiting_on_endpoint` newer than the last step, for 5 min or more);
- results under `VPKIT_DELIVERY_PATH` in the last 60 min.

All watch scripts refuse to start twice.

**Run `watch/session_guard.sh` whenever workers run unattended.** ViewPoint ends a session once its journal archive is full (`JOURNAL_FULL`, about every 30 min with two busy capsules). The guard restarts everything at 75 % of the limit ([05](05_FAILURES.md)).

Every alert also goes out as a desktop notification.

`capsule_watch.sh` writes one line whenever ViewPoint, the capsule adapter, an Xvfb, an xpra or a Firefox process appears or dies, with the process tree and the journal at that moment. This is how the capsule-death sequence in [05](05_FAILURES.md) was found.

## 4. One-command recovery

```bash
tools/recover_all.sh                       # restart ViewPoint, recreate capsules, prepare the site, start workers + watch
tools/recover_all.sh --keep-viewpoint      # ViewPoint is fine: only the missing capsules and the workers
tools/recover_all.sh gemini-3              # only these profiles
```
Stages, one JSON line each:
1. stop the profiles' workers (by recorded PID);
2. ViewPoint (`--restart`);
3. create the missing capsules with `vp_window.sh add-capsule`;
4. prepare every capsule in parallel ([02](02_FIREFOX_CAPSULES.md));
5. optional warm-up;
6. start the workers and the watch loop for the same profiles (start `capsule_watch.sh` yourself if you want the recorder).

It **aborts without starting workers** if a capsule could not be created (after one retry) or a capsule is not on a ready page.

Measured on 2026-12-20: **108 s** for two capsules with `--keep-viewpoint`, no human clicks. A full restart adds about 20 s for ViewPoint. The same recovery by hand took about 8 minutes.

The pointer moves on the real desktop during capsule creation.

**For an AI operator:** when ViewPoint or a capsule dies, `tools/recover_all.sh` is the whole procedure. Read its last JSON line: `done` with viewer URLs means everything is running again; `abort` names what to look at (the frame path is printed above it).

Next: [05 Failures](05_FAILURES.md).
