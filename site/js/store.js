// Everything the visitor enters stays in this browser. Pages on github.io share storage, hence the prefix.
const PREFIX = 'jobmatcher:';
const MAX_PASSED = 6000;

const read = (key, fallback) => {
  try { return JSON.parse(localStorage.getItem(PREFIX + key)) ?? fallback; } catch { return fallback; }
};
const write = (key, value) => {
  try { localStorage.setItem(PREFIX + key, JSON.stringify(value)); return true; } catch { return false; }
};

export const store = {
  get profile() { return read('profile', null); },
  set profile(value) { write('profile', value); },
  get matches() { return read('matches', []); },
  saveMatches: (value) => write('matches', value),
  get passed() { return read('passed', []); },
  set passed(value) { write('passed', value.slice(-MAX_PASSED)); },
  clear() {
    Object.keys(localStorage).filter((k) => k.startsWith(PREFIX)).forEach((k) => localStorage.removeItem(k));
  },
};
