# 03 · Automate a website (and record it)

Goal: understand how the worked example is built, then build and record your own automation for any website.
Previous: [02 Firefox capsules](02_FIREFOX_CAPSULES.md) · Next: [04 Workers and watch](04_WORKERS_AND_WATCH.md)

## 1. Architecture

```
ViewPoint Host-program capsule (private Xvfb + xpra) ──► Firefox (fixed profile)
      ▲ frames (ffmpeg x11grab)        ▲ input (xdotool; long text via a GTK clipboard owner)
      │                                │
  tools/gemini_task.py ── eyes and hands: deterministic primitives + verification gates (one JSON line, rc)
      ▲ one command per step
  tools/gemini_task_agent.py ── loop: frame + state → vision model → ONE command → hard-rule guard → run
      ▲ system prompt
  examples/gemini-task/OPERATING_MEMORY.md ── rules, round table, screen map, traps (byte-stable)
```

**The tool (`gemini_task.py`)**. Each call prints one JSON line. rc 0 = ok, 2 = setup or usage, 3 = not verified (a guard failed, with a frame).

| Command | What it does |
|---|---|
| `snap [--name X]` | One frame of the capsule into `$VPKIT_RUN/<profile>/` (`latest.png` is always the newest) |
| `view` | Live viewer URL of the capsule |
| `click --x --y` | Click. Refused on the Gemini STOP button zones |
| `key --keys K` | Only keys from an allowlist. **Escape, Ctrl+W and Ctrl+Shift+W are never allowed** |
| `scroll --dir up\|down`, `look --seconds N` | Scroll; wait and take a frame |
| `close-extra` | Closes every Firefox window except the main one, by window id |
| `reload` | F5 once |
| `vpn [--ensure]`, `new-task`, `send --where new\|follow --file F [--dry-run]`, `wait` | Site-specific steps of the example |

Every acting command first runs **guards**:
- exactly one big Firefox window, at 1280×900. Small popups are ignored; a second big window stops with `WINDOW_LAYOUT`;
- it clears known benign notices (for Gemini: "Try a short break" → Got it);
- `new-task` checks that the Task mode pill is really selected (pixel test) and retries once, else `TASK_MODE_NOT_SELECTED`.

**The worker (`gemini_task_agent.py`)**. Each turn it sends the model:
- the current frame;
- the round state;
- the external evidence (for the example, GitHub commits under `VPKIT_CLAIMS_PATH` and `VPKIT_DELIVERY_PATH` since the round started);
- the last result.

The model answers with **one** function call from a fixed enum: `vpn_ensure`, `new_task`, `send_a`, `send_b`, `look`, `click`, `key`, `scroll`, `close_extra_window`, `reload_error_page`, `round_done`, `stop_captcha`, `stop_login_wall`, `stop_usage_limit`, `stop_other`.

The program keeps only the hard rules:
- A at most once per round, and only in Task mode;
- B only after A;
- no new task while a round is open;
- `round_done` only when a delivery commit names the round's order (whole-ID match: `P1234` does not match `P12345`); the order is bound once per round;
- at most one reload in a row;
- a loop guard: 6 identical repeats give a `loop_warning`;
- the `stop_*` commands end the run with rc 4 and a desktop notification that contains the exact resume command.

Everything else is the model's judgement. Measured on 2026-12-20: a capable model given that initiative recovered from popups, extra windows and slow pages better than a rigid phase machine.

## 2. Design rules (each one learned the hard way)

1. **Deterministic checks live in the tool, not in the model.** Window count and size, the selected mode, and above all "done".
2. **"Done" must be external and verifiable.** In Gemini's Task mode the composer goes idle while the task is still researching. A delivery commit on GitHub that names the order is the only signal we trust. Pick yours: a file, a commit, a URL, or text read back.
3. **Never drive with keys that cancel or close.** Escape stops a running Gemini task. Ctrl+W / Ctrl+Shift+W quit Firefox and kill the capsule.
4. **Paste long text; do not type it.** The capsule's CLIPBOARD is held by a short-lived GTK owner process on the capsule display (60 s). A host `xclip` does not persist there.
5. **Special inputs must be typed.** A pasted `@GitHub` does not create Gemini's connector chip. The tool types `@GitHub`, clicks the picker row, then pastes the rest.
6. **Clear persisted drafts.** Gemini keeps composer drafts across new chats, so the tool clears the composer before every send.
7. **One worker per capsule.** An flock per profile refuses a second one (`ALREADY_RUNNING`).
8. **Frames stay in RAM** (`$VPKIT_RUN`, `/dev/shm`): never on disk, never in git.
9. **Screens the worker should not handle stop the loop** (`stop_captcha`, `stop_login_wall`, `stop_usage_limit`, `stop_other`): someone solves them in the capsule, then the worker resumes. Which screens you hand back is your choice; the enum is in `gemini_task_agent.py`.
10. **Several capsules can share one result repository.** Match results by an ID the worker reads on screen (`--order Pxxxx`), never by "the latest commit".

## 3a. Configure the worked example (Gemini Task)

What the example expects:
- **A Gemini account in the profile**, with the GitHub connector enabled in Gemini.
- **A GitHub repository and branch** (`VPKIT_DELIVERY_REPO`, `VPKIT_DELIVERY_BRANCH`). Text A tells Gemini what to do. In our use it took the next item from a queue file, recorded a claim under `claims/` (`VPKIT_CLAIMS_PATH`) and committed its result under `VPKIT_DELIVERY_PATH`, with the item ID (`P` plus 4–6 digits) in the commit message. The worker only reads these commits; your prompt defines the contract.
- **The Gemini model chip "Helium" and Task mode.** The screen map and `new-task --model Helium` assume them; change both if you use another model.
- **Prompt files** `$VPKIT_PROMPTS/texto_A.md` and `texto_B.md`. Start from [examples/gemini-task/prompts/](../examples/gemini-task/prompts/README.md). The worker refuses to start without them (`PROMPT_FILE_MISSING`).
- **The model endpoint** in `kit.env` ([04](04_WORKERS_AND_WATCH.md) §1).

## 3. Build a new automation (recipe)

1. **Open the site once by hand** in a capsule (role Human). With `snap`, capture every state:
   - empty, working and done;
   - popups and errors;
   - login and limits.
2. **Write the screen map.** Coordinates are for the 1280×900 capsule window. For each probe (mode selected? busy? notice?) note a few pixels and their RGB values. Pixel probes are fast, deterministic and testable.
3. **Copy the tool:** `cp tools/gemini_task.py tools/<site>_task.py`.
   - Keep `Capsule`, `snap`, `guard`, `clipboard`, `view`, `click`, `key`, `look` and `close-extra`.
   - Replace the layout constants, the probes (`mode`, `busy`, `clear_notices`, `vpn_on`) and the site steps.
4. **Define "done"** as an external, verifiable check and put it in the tool, like `github_commits`.
5. **Write `examples/<site>/OPERATING_MEMORY.md`**: rules, round table, screen map, traps. Keep it byte-stable; it is the cached prefix of every call.
6. **Copy the worker:** `cp tools/gemini_task_agent.py tools/<site>_task_agent.py`. Set the command enum, the context you send each turn, and the hard rules.
7. **Evaluate before going live.**
   - Label 8–10 real frames with the expected command, in a JSON list of `{frame, expect, state}`. `--eval` runs one call per case and prints hits.
   - Our numbers: 10/10 at low effort, 9/10 at medium, 7/8 in free mode at high effort. The misses were safe extra steps.
8. **One round with a human watching** the live viewer, then continuous mode ([04](04_WORKERS_AND_WATCH.md)).

## 4. Record what it does

Three levels, from cheapest to fullest:

| What | How | Where |
|---|---|---|
| Every decision | Automatic: one JSON row per step (`ts`, command, args with the model's note, tool rc, latency, tokens) | `$VPKIT_RUN/<profile>/agent.jsonl` (RAM) |
| Key frames | Automatic: `latest.png` plus the last frame of each kind (`agent.png`, `look.png`, `click.png`, …), overwritten each time | `$VPKIT_RUN/<profile>/` (RAM) |
| A video of the capsule | ffmpeg on the capsule's own display (below) | Wherever you choose |

```bash
# Find the capsule display, then record it (stop with q or Ctrl+C in that terminal)
out=$(python3 -I -c 'import sys; sys.path.insert(0,"tools"); import gemini_task as g; c=g.Capsule("gemini-1"); print(f"D={c.display} XA={c.xauth}") if c.display else sys.exit(2)') && eval "$out" &&
XAUTHORITY=$XA ffmpeg -f x11grab -framerate 10 -video_size 1280x900 -i $D -c:v libx264 -preset veryfast -crf 28 capsule-gemini-1.mp4
```
The video shows whatever the site shows, including account details.

Next: [04 Workers and watch](04_WORKERS_AND_WATCH.md).
