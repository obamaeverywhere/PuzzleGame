// Puzzle model: shuffling, slots, swaps, magnetic drops, locking, completion,
// and jigsaw edge geometry. Pure logic (no DOM), unit-tested under Node.

/** Small seeded PRNG (mulberry32) so tests are deterministic. */
export function makeRng(seed = (Math.random() * 2 ** 32) >>> 0) {
  let a = seed >>> 0;
  return () => {
    a = (a + 0x6d2b79f5) >>> 0;
    let t = a;
    t = Math.imul(t ^ (t >>> 15), t | 1);
    t ^= t + Math.imul(t ^ (t >>> 7), t | 61);
    return ((t ^ (t >>> 14)) >>> 0) / 4294967296;
  };
}

function shuffle(arr, rng) {
  for (let i = arr.length - 1; i > 0; i--) {
    const j = Math.floor(rng() * (i + 1));
    [arr[i], arr[j]] = [arr[j], arr[i]];
  }
  return arr;
}

/**
 * Random permutation with no fixed points. Every piece always sits in some
 * slot, so any permutation is solvable by swaps; a derangement additionally
 * guarantees that no piece starts home.
 */
export function derangement(n, rng) {
  if (n < 2) throw new Error('a puzzle needs at least two pieces');
  const p = [...Array(n).keys()];
  for (;;) { // rejection sampling: uniform, ~e tries on average
    shuffle(p, rng);
    if (p.every((v, i) => v !== i)) return p;
  }
}

export const OUTCOME = { CORRECT: 'correct', SWAPPED: 'swapped', REJECTED: 'rejected', RETURNED: 'returned' };
const same = (a, b) => a[0] === b[0] && a[1] === b[1];
const key = (s) => s[0] * 100 + s[1];

export class PuzzleBoard {
  /** size: board side in px (a multiple of grid). */
  constructor({ grid, size, jigsaw = false, lockCorrect = true, snap = 0.5, strict = false, rng = makeRng() }) {
    Object.assign(this, { grid, size, jigsaw, lockCorrect, snap, strict });
    this.tile = size / grid;
    this.layout = jigsaw ? new JigsawLayout(grid, rng) : null;
    const perm = derangement(grid * grid, rng);
    this.pieces = perm.map((target, id) => ({
      id, home: [Math.floor(id / grid), id % grid], slot: [Math.floor(target / grid), target % grid],
      pos: [0, 0], selected: false, locked: false,
    }));
    this.rebuild();
    for (const p of this.pieces) p.pos = this.slotOrigin(p.slot);
  }

  slotOrigin([r, c]) { return [c * this.tile, r * this.tile]; }
  slotCenter(s) { const [x, y] = this.slotOrigin(s); return [x + this.tile / 2, y + this.tile / 2]; }
  slotAt(x, y) {
    if (!(x >= 0 && x < this.size && y >= 0 && y < this.size)) return null;
    return [Math.floor(y / this.tile), Math.floor(x / this.tile)];
  }
  isPlaced(p) { return same(p.slot, p.home); }
  rebuild() {
    this.map = new Map(this.pieces.map((p) => [key(p.slot), p]));
    if (this.map.size !== this.pieces.length) throw new Error('two pieces share a slot');
    for (const p of this.pieces) p.locked = this.lockCorrect && this.isPlaced(p);
  }
  pieceAtSlot(s) { return this.map.get(key(s)) || null; }
  pieceAt(x, y) { const s = this.slotAt(x, y); return s ? this.pieceAtSlot(s) : null; }
  correctCount() { return this.pieces.filter((p) => this.isPlaced(p)).length; }
  isComplete() { return this.pieces.every((p) => this.isPlaced(p)); }

  swap(a, b) {
    const pa = this.pieceAtSlot(a), pb = this.pieceAtSlot(b);
    pa.slot = b; pb.slot = a;
    this.map.set(key(a), pb); this.map.set(key(b), pa);
    for (const p of [pa, pb]) p.locked = this.lockCorrect && this.isPlaced(p);
  }

  /** Drop `piece` with its centre at board-local (cx, cy). Magnetic snap toward home. */
  drop(piece, cx, cy) {
    const origin = piece.slot;
    const [hx, hy] = this.slotCenter(piece.home);
    const nearHome = Math.hypot(cx - hx, cy - hy) <= this.snap * this.tile;
    const target = nearHome ? piece.home : this.slotAt(cx, cy);
    if (!target || same(target, origin)) return { outcome: OUTCOME.RETURNED, piece };
    const occupant = this.pieceAtSlot(target);
    if (occupant.locked) return { outcome: OUTCOME.REJECTED, piece };
    if (this.strict && !same(target, piece.home)) return { outcome: OUTCOME.REJECTED, piece };
    this.swap(origin, target);
    return {
      outcome: this.isPlaced(piece) ? OUTCOME.CORRECT : OUTCOME.SWAPPED,
      piece, displaced: occupant, displacedCorrect: this.isPlaced(occupant),
    };
  }

  reshuffle(rng = makeRng()) {
    const perm = derangement(this.pieces.length, rng);
    this.pieces.forEach((p, i) => { p.slot = [Math.floor(perm[i] / this.grid), perm[i] % this.grid]; p.selected = false; });
    this.rebuild();
  }
}

// ----------------------------------------------------------------- jigsaw
export const PAD_RATIO = 0.27;       // overhang around a tile for tabs
const KNOB_CY = 0.11, KNOB_R = 0.13, STEPS = 28;

/** Canonical edge (0,0)->(1,0) with a round knob bulging toward +y*sign. */
function tabProfile(sign) {
  const a0 = Math.asin(-KNOB_CY / KNOB_R);
  const start = Math.PI - a0, end = a0;
  const pts = [[0, 0]];
  for (let i = 0; i < STEPS; i++) {
    const a = start + ((end - start) * i) / (STEPS - 1);
    pts.push([0.5 + KNOB_R * Math.cos(a), KNOB_CY + KNOB_R * Math.sin(a)]);
  }
  pts.push([1, 0]);
  return pts.map(([x, y]) => [x, y * sign]);
}

function edgeCurve(p0, p1, sign) {
  const d = [p1[0] - p0[0], p1[1] - p0[1]];
  const n = [-d[1], d[0]];
  return tabProfile(sign).map(([u, v]) => [p0[0] + u * d[0] + v * n[0], p0[1] + u * d[1] + v * n[1]]);
}

/**
 * Each interior edge's knob direction is chosen once; both neighbours trace
 * the identical global curve, so tabs and sockets always fit exactly.
 */
export class JigsawLayout {
  constructor(grid, rng) {
    this.grid = grid;
    const pick = () => (rng() < 0.5 ? -1 : 1);
    this.v = Array.from({ length: grid }, () => Array.from({ length: grid - 1 }, pick));
    this.h = Array.from({ length: grid - 1 }, () => Array.from({ length: grid }, pick));
  }
  /** Closed clockwise outline of cell (r, c) in board coordinates. */
  outline(r, c, tile) {
    const g = this.grid;
    const tl = [c * tile, r * tile], tr = [tl[0] + tile, tl[1]];
    const br = [tl[0] + tile, tl[1] + tile], bl = [tl[0], tl[1] + tile];
    return [
      ...(r > 0 ? edgeCurve(tl, tr, this.h[r - 1][c]) : [tl, tr]),
      ...(c < g - 1 ? edgeCurve(tr, br, this.v[r][c]) : [tr, br]),
      ...(r < g - 1 ? edgeCurve(bl, br, this.h[r][c]).reverse() : [br, bl]),
      ...(c > 0 ? edgeCurve(tl, bl, this.v[r][c - 1]).reverse() : [bl, tl]),
    ];
  }
}
