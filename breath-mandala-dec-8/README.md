# breath-mandala-dec-8

A two-person breath game. Each person wears a breath sensor. When the two of you
breathe together, a mandala fills in piece by piece. Finish it and the next level
is a bigger, more intricate mandala.

A breath take on Peter Corbett's [Mind Field](https://corbett.vc/mindfield/)
(group EEG meditation with a shared projected game), built on
[Liyah Coleman's breath capture code](https://github.com/colemanliyah/breath).

## What's in this folder

| Piece | Purpose |
|-------|---------|
| `index.html` | The game. Runs in Chrome, reads both boards over USB (Web Serial). No installs, no internet. |
| `sync.js` | The sync measure (below). |
| `mandala.js` | Builds and draws each level's mandala. |
| `breath_mandala/breath_mandala.ino` | Liyah's `breath_detect.ino`, unchanged pipeline, plus a live signal line and motion lines. Flash it to **each** board. |
| `Start.command` | Double-click on the Mac: serves this folder on localhost and opens it in Chrome. |
| `test/sync.test.js` | `node --test test/sync.test.js` (Node 18+, nothing to install). |

## Hardware: one board per person

Liyah's code reads breath from the **IMU built into an Arduino Nano 33 IoT**, worn
on the chest or belly (the breath belt just holds it in place). Breathing tilts the
board a tiny bit; her sketch filters that into INHALE / EXHALE.

So for two people you need **two Nano 33 IoT boards**, each on its own belt,
each on its own USB cable to the Mac. No wiring beyond USB.

- Use long USB cables (2–3 m) or a powered hub so people can sit comfortably.
- One board can't read two people: it only has one IMU. The game does accept lines
  prefixed `1:` or `2:` if a single board with two external sensors comes later.

## Before the session (once per board)

1. Arduino IDE → **Boards Manager** → install **Arduino SAMD Boards** (for the Nano 33 IoT).
2. **Library Manager** → install **Arduino_LSM6DS3**.
3. Open `breath_mandala/breath_mandala.ino`, pick the board and port, **Upload**.
4. Repeat for the second board.
5. Optional check: Serial Monitor at 115200. After ~14 s you should see
   `Calibration done…`, then `INHALE` / `EXHALE` as you breathe, and `~0.42`-style lines.

## Running the session

1. Plug in both boards. Strap each to a person's chest or belly, snug, same spot as they'll stay in.
2. Double-click `Start.command` (or open `index.html` in **Chrome** directly).
   Safari and Firefox don't have Web Serial; the keyboard still works there.
3. Click **Connect breather 1**, pick the first board; **Connect breather 2**, pick the other.
   - Both show up as "Arduino NanoIoT". To tell them apart, plug in breather 1's
     board first and connect it before plugging in the second, or watch the LED:
     it's on while that person inhales.
4. Connecting restarts calibration: **4 s warm-up + 10 s of normal breathing, sitting still.**
   The status under each button shows `Calibration done…` then `Running`.
5. If someone's inhale shows as exhale, press their **flip** button (no reflashing).
6. Click **Start baseline**: 30 s of each person breathing at their own pace.
   The game learns each person's usual inhale and exhale length. (Skip to play works too.)
7. Play. Press **Fullscreen** (or F) for the projector, **H** hides the controls.
8. **Download log** at the end saves a CSV of every breath, the sync score each
   second, levels and calibration messages.

### Trying it without the belts

- Hold **A** to inhale as breather 1, **L** as breather 2, release to exhale.
- Press **1** and **2** for practice breathers. Breather 2's practice partner tries
  to follow breather 1; **↑** / **↓** change its pace so you can watch sync fall apart.

## How sync works

Mind Field scores each person against their own resting baseline. This does the same
with breath timing instead of EEG.

- Each person's breath becomes an angle around a circle: inhale sweeps 0 → 180°
  over *their* usual inhale length, exhale 180° → 360° over *their* usual exhale.
  Usual lengths come from the baseline and keep adapting slowly.
- Sync = how close the two angles are: 1 when you're at the same point in the breath,
  0 when one inhales while the other exhales. Smoothed over ~1.5 s.
- People with different natural rhythms can still sync: you have to meet each other's pace.
- The mandala fills while sync is above **sync needed** (default 0.72, +0.01 per level, max +0.08).
  When you drift apart it slowly fades (**fade when apart**, default 1% a second).
- Level 1 takes 25 s of sync; each level adds 8 s (**sec / level** slider).
- If the board says the person moved (`MOTION`), they show "hold still…"; their
  breath counts again from the next INHALE / EXHALE.

## Levels

| Level | Symmetry | Rings | Pieces |
|------:|---------:|------:|-------:|
| 1 | 6-fold | 3 | 18 |
| 2 | 8-fold | 4 | 32 |
| 3 | 8-fold | 5 | 56 |
| 4 | 10-fold | 6 | 70 |
| 5 | 12-fold | 7 | 132 |
| 6 | 12-fold | 8 | 144 |
| 7 | 16-fold | 9 | 176 |
| 8 | 16-fold | 10 | 224 |
| 9 | 20-fold | 10 | 380 |
| 10 | 24-fold | 10 | 408 |

It keeps going past 10. Each level is generated from its number, so it looks the same every run.

## Things to tune after tomorrow

- `sync needed` and `sec / level` sliders in the page.
- In the sketch: `HYST_FRAC` and `MIN_PHASE_MS` (how eager INHALE/EXHALE switch),
  `MOTION_DPS` (how much movement pauses detection), `INHALE_RISES`.
- `STREAM = false` in the sketch gives Liyah's original output exactly.

## Credits

- Breath capture: Liyah Coleman, `breath_detect.ino` and `breath_scroll.html` in
  [colemanliyah/breath](https://github.com/colemanliyah/breath) (commit `dac1a97`, Nov 12 2026).
  The serial reading and 'R' to recalibrate follow her `breath_scroll.html`.
- Ideas from Peter Corbett's Mind Field and
  [mindfield-muse-toolkit](https://github.com/corbett3000/mindfield-muse-toolkit) (Apache-2.0):
  per-person baselines, hysteresis, a shared projected game. No code copied.
