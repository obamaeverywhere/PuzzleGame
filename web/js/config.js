// Central configuration for the web version (mirrors config.py).

export const W = 1280, H = 800;              // logical canvas size; CSS scales it
export const BOARD_SIZE = 640;
export const BOARD_POS = [48, 112];
export const PHOTO_SIZE = 720;
export const CROP_FRACTION = 0.9;

export const COLORS = {
  bgTop: '#080a18', bgBottom: '#160c2c',
  text: '#e8eeff', dim: '#96a0c3',
  cyan: '#00e5ff', blue: '#4080ff', purple: '#aa5aff', pink: '#ff50c8',
  green: '#3cf096', red: '#ff5064', amber: '#ffbe3c', white: '#ffffff',
};

export const DIFFICULTIES = [
  { key: 'easy', label: 'Easy', grid: 3, snap: 0.60, lock: true, hints: null },
  { key: 'medium', label: 'Medium', grid: 4, snap: 0.50, lock: true, hints: null },
  { key: 'hard', label: 'Hard', grid: 5, snap: 0.40, lock: false, hints: 3 },
  { key: 'expert', label: 'Expert', grid: 6, snap: 0.33, lock: false, hints: 0 },
];
export const difficultyByKey = (k) => DIFFICULTIES.find((d) => d.key === k) || DIFFICULTIES[0];

export const VISION = {
  numHands: 2,
  minDetection: 0.6, minPresence: 0.5, minTracking: 0.5,
  darkThreshold: 22,
  insetX: 0.12, insetY: 0.12,          // active region of the camera mapped to the screen
  // Pinch = thumb-index distance / palm size. Real OK-sign photos measure
  // 0.18-0.20, relaxed open hands 0.37-0.46. Press F3 in the game to tune.
  pinchOn: 0.26, pinchOff: 0.33,
  pinchOnFrames: 2, pinchOffFrames: 2,
  pinchMinIndexExtension: 0.42,        // real fists measure 0.30-0.39
  filterMinCutoff: 1.4, filterBeta: 0.02, filterDCutoff: 1.0,
  handLostGrace: 0.35,
  selectionCooldown: 0.25,
};

export const GESTURES = {
  hold: { open_palm: 0.45, fist: 0.8, two_fingers: 0.5, thumbs_up: 0.6 },
  cooldown: { open_palm: 2.0, fist: 1.5, two_fingers: 1.0, thumbs_up: 1.5 },
  rearm: 0.3,
  postPinchSuppress: 0.5,
  countdown: 3.0,
};

export const DEFAULT_SETTINGS = {
  difficulty: 'easy', jigsaw: false, showLandmarks: true, showFps: false,
  lockMode: 'auto', placementMode: 'swap', volume: 0.6, muted: false,
};

const KEY = 'gesture-puzzle-settings';
export function loadSettings() {
  try {
    const raw = JSON.parse(localStorage.getItem(KEY) || '{}');
    const s = { ...DEFAULT_SETTINGS };
    for (const k of Object.keys(s)) if (k in raw && typeof raw[k] === typeof s[k]) s[k] = raw[k];
    return s;
  } catch { return { ...DEFAULT_SETTINGS }; }
}
export function saveSettings(s) {
  try { localStorage.setItem(KEY, JSON.stringify(s)); } catch { /* storage may be unavailable */ }
}
export function lockEnabled(s) {
  if (s.lockMode === 'always') return true;
  if (s.lockMode === 'never') return false;
  return difficultyByKey(s.difficulty).lock;
}
