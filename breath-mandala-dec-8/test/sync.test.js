// node --test test/   (Node 18+, no installs)
const test = require('node:test');
const assert = require('node:assert');
const S = require('../sync.js');
const M = require('../mandala.js');

// Drive a breather with a steady rhythm from t0, return events up to t1.
function breathe(b, inhale, exhale, t0, t1) {
  let t = t0, state = 'INHALE';
  while (t < t1) {
    S.breatherEvent(b, state, t);
    t += state === 'INHALE' ? inhale : exhale;
    state = state === 'INHALE' ? 'EXHALE' : 'INHALE';
  }
}

function runPair(in1, ex1, off1, in2, ex2, off2, dur = 60) {
  const b1 = S.createBreather(), b2 = S.createBreather(), s = S.createSync();
  // interleave by stepping time
  const ev = [];
  const gen = (who, inh, exh, off) => { let t = off, st = 'INHALE'; while (t < dur) { ev.push([t, who, st]); t += st === 'INHALE' ? inh : exh; st = st === 'INHALE' ? 'EXHALE' : 'INHALE'; } };
  gen(b1, in1, ex1, off1); gen(b2, in2, ex2, off2);
  ev.sort((a, b) => a[0] - b[0]);
  let i = 0, sum = 0, n = 0;
  for (let t = 0; t < dur; t += 0.05) {
    while (i < ev.length && ev[i][0] <= t) { S.breatherEvent(ev[i][1], ev[i][2], ev[i][0]); i++; }
    const v = S.syncStep(s, b1, b2, t);
    if (t > dur / 2) { sum += v; n++; }
  }
  return { avg: sum / n, b1, b2 };
}

test('same rhythm, same moment = high sync', () => {
  assert.ok(runPair(3, 4, 0, 3, 4, 0).avg > 0.95);
});

test('same rhythm, opposite moments = low sync', () => {
  assert.ok(runPair(3, 3, 0, 3, 3, 3).avg < 0.1);
});

test('different paces drift apart = middling sync', () => {
  const { avg } = runPair(3, 4, 0, 2, 2.5, 0, 120);
  assert.ok(avg > 0.25 && avg < 0.75, String(avg));
});

test('learns each person\'s own lengths', () => {
  const { b1, b2 } = runPair(2, 5, 0, 4, 3, 0);
  assert.ok(Math.abs(b1.inhaleSec - 2) < 0.2 && Math.abs(b1.exhaleSec - 5) < 0.3);
  assert.ok(Math.abs(b2.inhaleSec - 4) < 0.3 && Math.abs(b2.exhaleSec - 3) < 0.2);
});

test('one person silent = no sync', () => {
  const b1 = S.createBreather(), b2 = S.createBreather(), s = S.createSync();
  breathe(b1, 3, 4, 0, 30);
  let v = 0; for (let t = 0; t < 30; t += 0.1) v = S.syncStep(s, b1, b2, t);
  assert.strictEqual(v, 0);
});

test('baseline adopts the median', () => {
  const b = S.createBreather();
  breathe(b, 2.5, 3.5, 0, 40);
  S.breatherAdoptBaseline(b);
  assert.ok(Math.abs(b.inhaleSec - 2.5) < 1e-9 && Math.abs(b.exhaleSec - 3.5) < 1e-9);
});

test('mandalas grow with each level and repeat exactly', () => {
  let prev = 0;
  for (let L = 1; L <= 10; L++) {
    const m = M.buildLevel(L);
    assert.ok(m.total > prev, `level ${L}: ${m.total} <= ${prev}`);
    prev = m.total;
  }
  assert.deepStrictEqual(M.buildLevel(4), M.buildLevel(4));
});
