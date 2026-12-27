// A made-up face for each employer, always the same for the same name, with a hat or tool for its field.
const NS = 'http://www.w3.org/2000/svg';
const GROUNDS = [['#2f5bea', '#ffcf3f'], ['#ffb62e', '#e8412f'], ['#ff7d6b', '#23307d'], ['#1f9d7a', '#ffd9c9'],
  ['#8fc7ff', '#f2413d'], ['#f6a5c8', '#1d6b57'], ['#5a3fc0', '#ff9b54'], ['#c9e265', '#3a3fa8']];
const SKINS = ['#f7d3b5', '#e8b088', '#c98a5e', '#9c623c', '#6b3f28', '#f2c3a0'];
const HAIRS = ['#1f1a2e', '#4b2a1c', '#a2552a', '#e2b04a', '#d8d5e0', '#7a2e3b'];

function hash(text) {
  let h = 2166136261;
  for (const c of String(text)) h = Math.imul(h ^ c.codePointAt(0), 16777619);
  return h >>> 0;
}

const GEAR = {
  software: '<path d="M108 214a92 92 0 0 1 184 0" fill="none" stroke="#1c1d3a" stroke-width="14"/><rect x="92" y="204" width="30" height="58" rx="14" fill="#1c1d3a"/><rect x="278" y="204" width="30" height="58" rx="14" fill="#1c1d3a"/>',
  construction: '<path d="M106 176a94 88 0 0 1 188 0Z" fill="#ffd21f"/><rect x="90" y="170" width="220" height="18" rx="9" fill="#f0b400"/><rect x="186" y="84" width="28" height="90" rx="12" fill="#f0b400"/>',
  hospitality: '<path d="M126 178v-44a40 40 0 0 1 22-74 58 58 0 0 1 104 0 40 40 0 0 1 22 74v44Z" fill="#fff"/><rect x="126" y="158" width="148" height="22" fill="#dfe4f2"/>',
  nursing: '<path d="M138 172l10-56h104l10 56Z" fill="#fff"/><path d="M194 124h12v12h12v12h-12v12h-12v-12h-12v-12h12Z" fill="#f2413d"/>',
  teaching: '<path d="M200 84l116 44-116 44-116-44Z" fill="#1c1d3a"/><path d="M142 150v28q58 24 116 0v-28l-58 22Z" fill="#2c2e55"/><path d="M304 132v52" stroke="#ffcf3f" stroke-width="7"/><circle cx="304" cy="190" r="9" fill="#ffcf3f"/>',
  logistics: '<path d="M112 172a88 78 0 0 1 176 0Z" fill="#23307d"/><path d="M200 172h122q-6-22-40-22h-82Z" fill="#1a2464"/>',
};
GEAR.data = GEAR['it-support'] = GEAR.software;
GEAR.mechanical = GEAR.electrical = GEAR.construction;
GEAR.research = GEAR.teaching;
const HATS = new Set(['construction', 'mechanical', 'electrical', 'hospitality', 'nursing', 'teaching', 'research', 'logistics']);

export function portrait(seed, area) {
  const h = hash(seed), pick = (list, shift) => list[(h >>> shift) % list.length];
  const [ground, top] = pick(GROUNDS, 0), skin = pick(SKINS, 4), hair = pick(HAIRS, 9);
  const hat = HATS.has(area), style = (h >>> 13) % 5, eyes = (h >>> 17) % 3, mouth = (h >>> 20) % 3;
  const back = style === 1 ? `<path d="M104 200a96 100 0 0 1 192 0v120H104Z" fill="${hair}"/>`
    : style === 3 ? `<circle cx="200" cy="96" r="${hat ? 0 : 38}" fill="${hair}"/>`
    : style === 4 ? [[118, 170], [150, 124], [200, 106], [250, 124], [282, 170], [108, 222], [292, 222]].map(([x, y]) => `<circle cx="${x}" cy="${y}" r="38" fill="${hair}"/>`).join('') : '';
  const fringe = [
    `<path d="M116 200a84 88 0 0 1 168 0q-40-44-96-44-44 0-72 44Z" fill="${hair}"/>`,
    `<path d="M116 214a84 100 0 0 1 168 0q-24-60-84-66-60 6-84 66Z" fill="${hair}"/>`,
    '',
    `<path d="M116 196a84 82 0 0 1 168 0q-84-46-168 0Z" fill="${hair}"/>`,
    `<path d="M120 188a80 74 0 0 1 160 0q-80-34-160 0Z" fill="${hair}"/>`][style];
  const eye = (x) => eyes === 1 ? `<path d="M${x - 11} 226q11-13 22 0" fill="none" stroke="#1c1d3a" stroke-width="7" stroke-linecap="round"/>` : `<circle cx="${x}" cy="222" r="8" fill="#1c1d3a"/>`;
  const glasses = eyes === 2 ? '<g fill="none" stroke="#1c1d3a" stroke-width="6"><circle cx="168" cy="222" r="25"/><circle cx="232" cy="222" r="25"/><path d="M193 222h14"/></g>' : '';
  const smile = [`<path d="M174 268q26 26 52 0" fill="none" stroke="#1c1d3a" stroke-width="7" stroke-linecap="round"/>`,
    `<path d="M172 264h56a28 26 0 0 1-56 0Z" fill="#fff" stroke="#1c1d3a" stroke-width="5" stroke-linejoin="round"/>`,
    `<path d="M178 272q30 14 46-8" fill="none" stroke="#1c1d3a" stroke-width="7" stroke-linecap="round"/>`][mouth];
  const svg = document.createElementNS(NS, 'svg');
  svg.setAttribute('viewBox', '40 50 320 350');
  svg.setAttribute('preserveAspectRatio', 'xMidYMax meet');
  svg.setAttribute('aria-hidden', 'true');
  svg.classList.add('portrait');
  // Only fixed shapes and colours from the lists above go in here, never text from an ad
  svg.innerHTML = `<rect x="-600" y="-400" width="1600" height="1000" fill="${ground}"/>${back}
    <path d="M76 420q0-92 84-98h80q84 6 84 98Z" fill="${top}"/><path d="M170 290h60v36a30 28 0 0 1-60 0Z" fill="${skin}"/>
    <path d="M170 300q30 26 60 0v14q-30 24-60 0Z" fill="#1c1d3a" opacity=".16"/>
    <rect x="116" y="130" width="168" height="182" rx="82" fill="${skin}"/>${fringe}${eye(168)}${eye(232)}${glasses}
    <path d="M200 228q-10 20 2 22" fill="none" stroke="#1c1d3a" stroke-width="5" stroke-linecap="round" opacity=".45"/>${smile}${GEAR[area] ?? ''}`;
  return svg;
}
