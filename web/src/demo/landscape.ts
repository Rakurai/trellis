/**
 * The demo's synthetic picture: a lake under steady rain at dusk, drawn as an inline SVG and served as a `data:` URI, so showing it
 * is no request to any origin. Every shape comes from a fixed formula, so the picture is the same on every load.
 */

const WIDTH = 1024;
const HEIGHT = 640;
const SHORE = 428;

const n = (value: number) => Math.round(value * 10) / 10;

/** A ridge line across the picture closed down to the shore, from a few fixed waves. */
function ridge(base: number, amplitude: number, waves: [frequency: number, phase: number, weight: number][]): string {
  const points: string[] = [];
  for (let x = 0; x <= WIDTH; x += 8) {
    const height = waves.reduce((sum, [frequency, phase, weight]) => sum + weight * Math.sin(x * frequency + phase), 0);
    points.push(`${x} ${n(base - amplitude * Math.abs(height))}`);
  }
  return `M0 ${SHORE} L${points.join(" L")} L${WIDTH} ${SHORE} Z`;
}

/** Pines standing along a hill line, as dark triangles of varying height. */
function pines(base: number, count: number): string {
  const trees: string[] = [];
  for (let i = 0; i < count; i += 1) {
    const x = (i * 29 + (i * 17) % 13) % WIDTH;
    const height = 26 + ((i * 53) % 34);
    const width = 7 + ((i * 7) % 6);
    const top = base - height + ((i * 11) % 8);
    trees.push(`M${x} ${top} L${x + width} ${base + 6} L${x - width} ${base + 6} Z`);
  }
  return trees.join(" ");
}

function rain(count: number, length: number, spread: number): string {
  const streaks: string[] = [];
  for (let i = 0; i < count; i += 1) {
    const x = (i * 179 + (i * i) % 41) % (WIDTH + 40);
    const y = (i * 97 + (i * 13) % 29) % (HEIGHT - 20);
    const size = length + ((i * 7) % spread);
    streaks.push(`M${x} ${y} l${n(-size * 0.2)} ${size}`);
  }
  return streaks.join(" ");
}

function ripples(): string {
  const rings: string[] = [];
  for (let i = 0; i < 26; i += 1) {
    const depth = (i * 37) % 100;
    const y = SHORE + 14 + depth * 1.9;
    const x = (i * 211 + 60) % WIDTH;
    const rx = 8 + depth * 0.45 + ((i * 5) % 9);
    rings.push(`<ellipse cx="${x}" cy="${n(y)}" rx="${n(rx)}" ry="${n(rx * 0.16)}"/>`);
  }
  return rings.join("");
}

function reeds(): string {
  const blades: string[] = [];
  for (let i = 0; i < 46; i += 1) {
    const x = i < 26 ? 8 + i * 6.5 : 800 + (i - 26) * 10;
    const height = 70 + ((i * 41) % 90);
    const lean = ((i * 19) % 25) - 12;
    blades.push(`M${n(x)} ${HEIGHT} Q${n(x + lean * 0.3)} ${HEIGHT - height * 0.6} ${n(x + lean)} ${HEIGHT - height}`);
  }
  return blades.join(" ");
}

function cloud(x: number, y: number, rx: number, ry: number, shade: string, opacity: number): string {
  return `<ellipse cx="${x}" cy="${y}" rx="${rx}" ry="${ry}" fill="${shade}" opacity="${opacity}"/>`;
}

const FAR = ridge(330, 78, [
  [0.011, 0.4, 0.45],
  [0.027, 2.1, 0.3],
  [0.061, 0.9, 0.25],
]);
const MID = ridge(372, 58, [
  [0.016, 1.7, 0.5],
  [0.043, 0.3, 0.3],
  [0.09, 2.6, 0.2],
]);
const NEAR = ridge(404, 30, [
  [0.02, 3.4, 0.55],
  [0.057, 1.2, 0.45],
]);

const SVG = `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${WIDTH} ${HEIGHT}" width="${WIDTH}" height="${HEIGHT}">
<defs>
<linearGradient id="sky" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="#121a2c"/><stop offset=".38" stop-color="#2b3d57"/><stop offset=".72" stop-color="#7a8a9a"/><stop offset="1" stop-color="#e3b88f"/>
</linearGradient>
<radialGradient id="glow" cx=".66" cy=".9" r=".7">
<stop offset="0" stop-color="#ffdca8" stop-opacity="1"/><stop offset=".45" stop-color="#f0b583" stop-opacity=".42"/><stop offset="1" stop-color="#f0b583" stop-opacity="0"/>
</radialGradient>
<linearGradient id="far" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#55677f"/><stop offset="1" stop-color="#8c9aa6"/></linearGradient>
<linearGradient id="mid" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#34455e"/><stop offset="1" stop-color="#5a6c80"/></linearGradient>
<linearGradient id="near" x1="0" y1="0" x2="0" y2="1"><stop offset="0" stop-color="#1c2a3c"/><stop offset="1" stop-color="#2c3e50"/></linearGradient>
<linearGradient id="mist" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="#dfe7ee" stop-opacity="0"/><stop offset=".55" stop-color="#dfe7ee" stop-opacity=".42"/><stop offset="1" stop-color="#dfe7ee" stop-opacity="0"/>
</linearGradient>
<linearGradient id="lake" x1="0" y1="0" x2="0" y2="1">
<stop offset="0" stop-color="#9c9a96"/><stop offset=".22" stop-color="#506378"/><stop offset="1" stop-color="#0e1624"/>
</linearGradient>
<radialGradient id="vignette" cx=".5" cy=".46" r=".78">
<stop offset=".55" stop-color="#05080f" stop-opacity="0"/><stop offset="1" stop-color="#05080f" stop-opacity=".62"/>
</radialGradient>
<filter id="soft" x="-5%" y="-5%" width="110%" height="110%"><feGaussianBlur stdDeviation="3.2"/></filter>
<filter id="haze" x="-20%" y="-60%" width="140%" height="220%"><feGaussianBlur stdDeviation="22"/></filter>
<clipPath id="lakeArea"><rect x="0" y="${SHORE}" width="${WIDTH}" height="${HEIGHT - SHORE}"/></clipPath>
<g id="land">
<path d="${FAR}" fill="url(#far)"/>
<rect x="0" y="${SHORE - 120}" width="${WIDTH}" height="120" fill="url(#mist)"/>
<path d="${MID}" fill="url(#mid)"/>
<rect x="0" y="${SHORE - 70}" width="${WIDTH}" height="70" fill="url(#mist)" opacity=".7"/>
<path d="${NEAR}" fill="url(#near)"/>
<path d="${pines(398, 70)}" fill="#142030"/>
</g>
</defs>
<rect width="${WIDTH}" height="${SHORE}" fill="url(#sky)"/>
<rect width="${WIDTH}" height="${SHORE}" fill="url(#glow)"/>
<g filter="url(#haze)">
${cloud(180, 70, 330, 62, "#0d1424", 0.62)}${cloud(620, 48, 380, 54, "#0b1120", 0.6)}${cloud(930, 110, 260, 58, "#10192b", 0.55)}
${cloud(330, 190, 300, 46, "#44566e", 0.5)}${cloud(760, 215, 340, 40, "#566880", 0.45)}${cloud(80, 255, 220, 34, "#6b7c90", 0.4)}
</g>
<use href="#land"/>
<rect y="${SHORE}" width="${WIDTH}" height="${HEIGHT - SHORE}" fill="url(#lake)"/>
<g clip-path="url(#lakeArea)">
<use href="#land" transform="translate(0 ${SHORE * 2}) scale(1 -1)" opacity=".42" filter="url(#soft)"/>
<rect y="${SHORE}" width="${WIDTH}" height="46" fill="url(#mist)" opacity=".5"/>
<g fill="none" stroke="#e6eef6" stroke-opacity=".2" stroke-width="1">${ripples()}</g>
</g>
<g fill="none" stroke="#dce8f3" stroke-linecap="round">
<path d="${rain(150, 20, 18)}" stroke-width=".8" stroke-opacity=".16"/>
<path d="${rain(110, 30, 26)}" stroke-width="1.1" stroke-opacity=".22" transform="translate(13 7)"/>
<path d="${rain(60, 46, 30)}" stroke-width="1.5" stroke-opacity=".3" transform="translate(5 17)"/>
</g>
<path d="${reeds()}" fill="none" stroke="#070c14" stroke-width="2.2" stroke-linecap="round"/>
<path d="M0 ${HEIGHT} L0 ${HEIGHT - 26} Q120 ${HEIGHT - 44} 250 ${HEIGHT - 20} L300 ${HEIGHT} Z M780 ${HEIGHT} Q860 ${HEIGHT - 40} ${WIDTH} ${HEIGHT - 28} L${WIDTH} ${HEIGHT} Z" fill="#070c14"/>
<rect width="${WIDTH}" height="${HEIGHT}" fill="url(#vignette)"/>
<text x="${WIDTH - 18}" y="${HEIGHT - 16}" text-anchor="end" font-family="Inter, Helvetica, Arial, sans-serif" font-size="14" letter-spacing="1.2" fill="#f4f7fa" fill-opacity=".62">SYNTHETIC EXAMPLE · NOT RENDERED</text>
</svg>`;

/** The picture as a self-contained address; nothing about it reaches a server. */
export const rainStudyImage = `data:image/svg+xml;charset=utf-8,${encodeURIComponent(SVG)}`;
