# 02 · Firefox capsules with fixed profiles

Goal: a Firefox capsule that is logged in, survives restarts, and is ready for a worker.
Previous: [01 Cold start](01_COLD_START.md) · Next: [03 Automate a website](03_AUTOMATE_A_WEBSITE.md)

## How it fits together

```
ViewPoint window (desktop :0)
  └─ Host-program capsule = private Xvfb display + xpra (start-desktop, --exit-with-children)
       └─ $VPKIT_WRAPPERS/firefox-<name>   (launcher ViewPoint starts)
            └─ $VPKIT_FIREFOX/firefox --no-remote --profile $VPKIT_PROFILES/<name>
```

- ViewPoint starts the program with `--no-remote --profile <temporary dir>`. The launcher drops the temporary profile and uses the **fixed** one, so logins survive capsule and ViewPoint restarts.
- One profile can be open in **one capsule at a time**.
- xpra runs with `--exit-with-children`: when Firefox exits, the capsule closes. **Never press Ctrl+W or Ctrl+Shift+W in a capsule**: on the last tab or window they quit Firefox and kill the capsule.
- **Why not the snap Firefox:** inside the capsule's private display it exits before showing a window (`host_program_unavailable: program exited before publishing an X11 window`). The Mozilla tarball works. The kit never touches a snap Firefox the human uses on the desktop.

## Roles

| Role | Who drives | Use |
|---|---|---|
| **Agent** | The AI. The human's clicks in the tile are blocked | Normal running |
| **Human** | The human | First login, CAPTCHA, anything only a person may do |

Switch roles in the tile, or take control and give it back. Human control needs `MV_RECORDING_DESTINATION`, which `start_viewpoint.sh` sets.

## Live view

```bash
python3 -I tools/gemini_task.py --profile <name> view
```
It prints the capsule's own xpra HTML5 viewer URL (loopback). Open it in a normal browser. It shows the capsule live and is read-only in Agent role. The port changes every time the capsule is created.

The viewer has no password: any local user of the machine can open a loopback port. The ViewPoint tile itself can freeze while the capsule keeps working: its capture helper once died with a Go race (`concurrent map read and map write`). Use the viewer URL or `$VPKIT_RUN/<name>/latest.png` instead.

## First start of a new profile (human, once)

1. `tools/new_firefox_profile.sh <name>` ([01](01_COLD_START.md) §2), then add the capsule ([01](01_COLD_START.md) §4) and switch it to **Human**.
2. A brand-new profile opens on Firefox's welcome page with Mozilla's terms of use ("Le damos la bienvenida a Firefox" → **Continuar**). If Firefox shows "Restore session", choose **Start new session**.
3. Log in to the site (for the example: Google, then `gemini.google.com/app`). The kit never stores or types credentials; the login lives only in the profile.
4. Example only: Gemini's sidebar must be open (click **Open sidebar**, top left). Otherwise every coordinate in the screen map shifts.
5. Switch the capsule back to **Agent**.

### VPN (example only: Gemini's Task mode appeared only with a US location)
Firefox 162 has a built-in VPN button in the toolbar. Its panel **closes as soon as the pointer moves**, so use the keyboard:
Labels below are the es-ES ones we measured, with the English meaning in brackets.
1. Click `VPN`.
2. Tab twice (the first Tab lands on an ⓘ help button that opens a help tab), Enter on **Activar** [Activate]. Location: **Estados Unidos** [United States].
3. Tab three times to **Administrar las reglas de VPN** [Manage VPN rules], Enter, **Establecer regla** [Set rule]: site `gemini.google.com`, state **Siempre activada** [Always on], **Establecer** [Set].
4. Close that settings tab **with the mouse** (not Ctrl+W), then F5 on Gemini.

`python3 -I tools/gemini_task.py --profile <name> vpn` reads the state (green check or not). `vpn --ensure` only switches an already configured VPN on (steps 1–2). It does not pick the country or add the rule, and it does not check the country. Do steps 2–4 once per profile.

### Check the profile is ready (example)
First create the prompts and settings of the example ([03](03_AUTOMATE_A_WEBSITE.md) §3a), then:
```bash
source tools/_env.sh
python3 -I tools/gemini_task.py --profile <name> new-task                          # must print "mode": "task"
python3 -I tools/gemini_task.py --profile <name> send --where new --file "$VPKIT_PROMPTS/texto_A.md" --dry-run
```
Both must return `ok: true`. The dry run types the text without sending; the tools clear the composer before every real send.

## Prepare a capsule after a restart (no human)

`tools/recover_all.sh` does this for every profile in parallel ([04](04_WORKERS_AND_WATCH.md)):
- waits for the Firefox window (1280×900);
- clicks "Start new session" if the restore page shows;
- opens `gemini.google.com/app` if needed;
- dismisses Firefox's translation offer;
- reports VPN state and mode.

The click positions were measured on the es-ES Firefox UI at 1280×900. Another locale needs those two positions re-measured ([03](03_AUTOMATE_A_WEBSITE.md) §2).

Next: [03 Automate a website](03_AUTOMATE_A_WEBSITE.md).
