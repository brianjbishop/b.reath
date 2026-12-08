// Breath sync for two people.
//
// Each person's breath arrives as INHALE / EXHALE events (from Liyah Coleman's
// breath_detect sketch, or a held key). From those events we estimate where each
// person is in their own breath cycle, as an angle:
//
//   inhale  : 0 -> PI   over that person's typical inhale length
//   exhale  : PI -> 2PI over that person's typical exhale length
//
// "Typical" is learned per person (a short baseline, then a slow running average),
// so someone with a long exhale is compared against their own rhythm, not a fixed
// clock. This is the same idea as Mind Field scoring each person against their own
// resting level, applied to breath timing instead of EEG.
//
// Sync = (1 + cos(angle1 - angle2)) / 2, smoothed. 1 = same point in the breath,
// 0 = opposite (one inhaling while the other exhales).
//
// Classic script (no modules) so index.html still works opened straight from disk.
// Also exports for Node so the tests can run it.

(function (root) {
  const TAU = Math.PI * 2;

  const DEFAULTS = {
    inhaleSec: 2.0,        // starting guess before we have seen a real breath
    exhaleSec: 2.8,
    minPhaseSec: 0.6,      // ignore phases shorter than this when learning
    maxPhaseSec: 12,       // and longer than this (a hold, or the sensor dropped)
    learnRate: 0.25,       // how fast the typical lengths follow new breaths
    idleSec: 12,           // no event for this long = person counts as not breathing
    smoothSec: 1.5,        // smoothing on the sync score
  };

  function createBreather(opts) {
    const o = Object.assign({}, DEFAULTS, opts || {});
    return {
      o,
      state: 'NONE',       // NONE | INHALE | EXHALE
      since: 0,            // seconds, when the current phase began
      lastEvent: -Infinity,
      inhaleSec: o.inhaleSec,
      exhaleSec: o.exhaleSec,
      breaths: 0,          // full breaths seen (exhale -> inhale)
      learned: { inhale: [], exhale: [] },
    };
  }

  // Feed one event. t = seconds on any steady clock.
  function breatherEvent(b, state, t) {
    if (state !== 'INHALE' && state !== 'EXHALE') return;
    if (state === b.state) { b.lastEvent = t; return; }
    const len = t - b.since;
    const o = b.o;
    if (b.state !== 'NONE' && len >= o.minPhaseSec && len <= o.maxPhaseSec) {
      if (b.state === 'INHALE') {
        b.inhaleSec += o.learnRate * (len - b.inhaleSec);
        b.learned.inhale.push(len);
      } else {
        b.exhaleSec += o.learnRate * (len - b.exhaleSec);
        b.learned.exhale.push(len);
      }
    }
    if (b.state === 'EXHALE' && state === 'INHALE') b.breaths++;
    b.state = state;
    b.since = t;
    b.lastEvent = t;
  }

  // Set the typical lengths straight from a baseline (median of what was seen).
  function breatherAdoptBaseline(b) {
    const med = a => {
      if (!a.length) return null;
      const s = a.slice().sort((x, y) => x - y);
      return s[Math.floor(s.length / 2)];
    };
    const i = med(b.learned.inhale), e = med(b.learned.exhale);
    if (i) b.inhaleSec = i;
    if (e) b.exhaleSec = e;
  }

  function breatherActive(b, t) {
    return b.state !== 'NONE' && (t - b.lastEvent) <= b.o.idleSec;
  }

  // Angle in [0, 2PI). A phase held longer than usual parks at its end.
  function breatherAngle(b, t) {
    if (b.state === 'NONE') return null;
    const el = Math.max(0, t - b.since);
    if (b.state === 'INHALE') return Math.PI * Math.min(el / b.inhaleSec, 1);
    return Math.PI + Math.PI * Math.min(el / b.exhaleSec, 1) - (el >= b.exhaleSec ? 1e-6 : 0);
  }

  function instantSync(a1, a2) {
    if (a1 == null || a2 == null) return 0;
    return (1 + Math.cos(a1 - a2)) / 2;
  }

  function createSync(opts) {
    const o = Object.assign({}, DEFAULTS, opts || {});
    return { o, value: 0, raw: 0, last: null };
  }

  // Advance the smoothed sync score to time t.
  function syncStep(s, b1, b2, t) {
    const both = breatherActive(b1, t) && breatherActive(b2, t);
    s.raw = both ? instantSync(breatherAngle(b1, t), breatherAngle(b2, t)) : 0;
    const dt = s.last == null ? 0 : Math.max(0, Math.min(0.25, t - s.last));
    s.last = t;
    s.value += (s.raw - s.value) * (1 - Math.exp(-dt / s.o.smoothSec));
    return s.value;
  }

  const api = {
    TAU, DEFAULTS,
    createBreather, breatherEvent, breatherAdoptBaseline, breatherActive, breatherAngle,
    instantSync, createSync, syncStep,
  };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.BreathSync = api;
})(typeof window !== 'undefined' ? window : globalThis);
