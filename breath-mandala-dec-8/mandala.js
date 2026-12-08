// Mandalas that get more complex each level, drawn piece by piece as progress grows.
//
// A level is a list of rings. Each ring repeats one shape around the circle.
// Higher levels add folds (symmetry), rings and finer shapes, so there is more to
// complete. Every level is generated from its number, so level 4 always looks the
// same from one run to the next.
//
// Classic script, also exported for Node.

(function (root) {
  const TAU = Math.PI * 2;
  const FOLDS = [6, 8, 8, 10, 12, 12, 16, 16, 20, 24, 24, 32];
  const SHAPES = ['petal', 'dot', 'lotus', 'diamond', 'spike', 'arc', 'teardrop'];

  function rng(seed) {                       // small deterministic random
    let x = (seed * 2654435761) >>> 0 || 1;
    return () => {
      x ^= x << 13; x >>>= 0; x ^= x >> 17; x ^= x << 5; x >>>= 0;
      return x / 4294967296;
    };
  }

  // level: 1, 2, 3 ...
  function buildLevel(level) {
    const L = Math.max(1, level | 0);
    const folds = FOLDS[Math.min(L - 1, FOLDS.length - 1)] + 4 * Math.max(0, L - FOLDS.length);
    const ringCount = Math.min(2 + L, 10);
    const r = rng(L * 97 + 13);
    const rings = [];
    for (let k = 0; k < ringCount; k++) {
      const radius = 0.10 + 0.86 * (k + 1) / ringCount;     // fraction of mandala radius
      const band = 0.86 / ringCount;                          // ring thickness
      const mult = k === 0 ? 1 : [1, 1, 2, 2, 3][Math.floor(r() * (k < 3 ? 2 : 5))];
      const count = folds * mult;
      const shape = k === 0 ? 'petal' : SHAPES[Math.floor(r() * SHAPES.length)];
      const offset = (k % 2) * (Math.PI / count);           // stagger alternate rings
      const hue = (r() * 40 + k * (300 / ringCount)) % 360;
      rings.push({ radius, band, count, shape, offset, hue });
    }
    const total = rings.reduce((n, g) => n + g.count, 0);
    return { level: L, folds, rings, total };
  }

  // Draw one shape pointing outward (+y is outward), size w (across) by h (out).
  function shapePath(ctx, shape, w, h) {
    ctx.beginPath();
    switch (shape) {
      case 'petal':
        ctx.moveTo(0, -h / 2);
        ctx.bezierCurveTo(w / 2, -h / 4, w / 2, h / 4, 0, h / 2);
        ctx.bezierCurveTo(-w / 2, h / 4, -w / 2, -h / 4, 0, -h / 2);
        break;
      case 'dot':
        ctx.arc(0, 0, Math.min(w, h) * 0.35, 0, TAU);
        break;
      case 'lotus':
        ctx.moveTo(0, -h / 2);
        ctx.quadraticCurveTo(w * 0.7, 0, 0, h / 2);
        ctx.quadraticCurveTo(-w * 0.7, 0, 0, -h / 2);
        ctx.moveTo(-w / 2, -h / 2);
        ctx.quadraticCurveTo(-w * 0.2, 0, 0, h * 0.2);
        ctx.quadraticCurveTo(w * 0.2, 0, w / 2, -h / 2);
        break;
      case 'diamond':
        ctx.moveTo(0, -h / 2); ctx.lineTo(w / 2, 0); ctx.lineTo(0, h / 2); ctx.lineTo(-w / 2, 0);
        ctx.closePath();
        break;
      case 'spike':
        ctx.moveTo(-w / 2, -h / 2); ctx.lineTo(0, h / 2); ctx.lineTo(w / 2, -h / 2);
        ctx.closePath();
        break;
      case 'arc':
        ctx.arc(0, -h / 2, h, Math.PI / 2 - 0.5, Math.PI / 2 + 0.5);
        break;
      case 'teardrop':
        ctx.moveTo(0, h / 2);
        ctx.bezierCurveTo(w * 0.6, 0, w * 0.4, -h / 2, 0, -h / 2);
        ctx.bezierCurveTo(-w * 0.4, -h / 2, -w * 0.6, 0, 0, h / 2);
        break;
    }
  }

  // progress 0..1. glow 0..1 brightens filled pieces (used when in sync).
  // breathe: a small scale pulse driven by the players' breath.
  function drawMandala(ctx, m, cx, cy, R, progress, opts) {
    const o = Object.assign({ glow: 0, spin: 0, ghost: 0.10, breathe: 0 }, opts || {});
    const filledF = Math.max(0, Math.min(1, progress)) * m.total;
    let idx = 0;
    ctx.save();
    ctx.translate(cx, cy);
    ctx.rotate(o.spin);
    ctx.scale(1 + o.breathe * 0.03, 1 + o.breathe * 0.03);
    ctx.lineJoin = 'round';

    // centre seed
    ctx.beginPath();
    ctx.arc(0, 0, R * 0.05, 0, TAU);
    ctx.fillStyle = `hsla(45, 90%, ${55 + 20 * o.glow}%, ${0.35 + 0.65 * Math.min(1, filledF)})`;
    ctx.fill();

    for (const g of m.rings) {
      const rad = g.radius * R;
      const w = Math.min((TAU * rad / g.count) * 0.9, g.band * R * 0.9);
      const h = g.band * R * 0.85;
      for (let i = 0; i < g.count; i++, idx++) {
        const a = g.offset + (i / g.count) * TAU;
        const amt = Math.max(0, Math.min(1, filledF - idx));   // 0 = not yet, 1 = done
        ctx.save();
        ctx.rotate(a);
        ctx.translate(0, rad - h / 2);
        // ghost outline of what is still to complete
        shapePath(ctx, g.shape, w, h);
        ctx.strokeStyle = `rgba(255,255,255,${o.ghost})`;
        ctx.lineWidth = 1;
        ctx.stroke();
        if (amt > 0) {
          const s = 0.4 + 0.6 * easeOut(amt);
          ctx.scale(s, s);
          shapePath(ctx, g.shape, w, h);
          const light = 50 + 15 * o.glow;
          ctx.fillStyle = `hsla(${g.hue}, 80%, ${light}%, ${0.25 + 0.6 * amt})`;
          ctx.strokeStyle = `hsla(${g.hue}, 95%, ${light + 15}%, ${amt})`;
          ctx.lineWidth = 1.5;
          if (g.shape === 'arc') ctx.stroke();
          else { ctx.fill(); ctx.stroke(); }
        }
        ctx.restore();
      }
    }
    ctx.restore();
  }

  function easeOut(x) { return 1 - Math.pow(1 - x, 3); }

  const api = { buildLevel, drawMandala, FOLDS };
  if (typeof module !== 'undefined' && module.exports) module.exports = api;
  else root.Mandala = api;
})(typeof window !== 'undefined' ? window : globalThis);
