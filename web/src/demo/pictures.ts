/**
 * The demo's reference pictures: each role offers three visibly different choices, and the example draft shows a drawn expected
 * output. Every picture is an inline SVG served as a `data:` address, so showing one is no request to any origin, and each says it
 * is synthetic in its own corner.
 */

export interface DemoPicture {
  id: string;
  role: string;
  name: string;
  /** What the image would contribute to the result, in words an operator would use. */
  purpose: string;
  src: string;
}

const W = 320;
const H = 200;

const svg = (body: string, defs = "") =>
  `data:image/svg+xml;charset=utf-8,${encodeURIComponent(
    `<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 ${W} ${H}" width="${W}" height="${H}"><defs>${defs}</defs>${body}<text x="${W - 8}" y="${H - 7}" text-anchor="end" font-family="Helvetica, Arial, sans-serif" font-size="9" letter-spacing=".8" fill="#fff" fill-opacity=".6">SYNTHETIC</text></svg>`,
  )}`;

const gradient = (id: string, stops: [offset: number, color: string][], vertical = true) =>
  `<linearGradient id="${id}" x1="0" y1="0" x2="${vertical ? 0 : 1}" y2="${vertical ? 1 : 0}">${stops.map(([offset, color]) => `<stop offset="${offset}" stop-color="${color}"/>`).join("")}</linearGradient>`;

/** A harbor at night: sea, a quay on the left, a lighthouse on the right and a low moon. */
const harbor = svg(
  `<rect width="${W}" height="120" fill="url(#sky)"/><circle cx="92" cy="46" r="15" fill="#f4e7c8"/>
<rect y="120" width="${W}" height="80" fill="url(#sea)"/>
<path d="M0 120 L0 150 L88 150 L104 120 Z" fill="#0b1018"/><rect x="208" y="58" width="16" height="62" fill="#e9e4da"/><path d="M204 58 L228 58 L216 40 Z" fill="#b94a3f"/><rect x="211" y="46" width="10" height="8" fill="#ffd77a"/>
<path d="M60 128 h200 M84 140 h150 M110 152 h96" stroke="#f4e7c8" stroke-opacity=".35" stroke-width="2"/>`,
  gradient("sky", [[0, "#0a1020"], [1, "#2a4259"]]) + gradient("sea", [[0, "#1a2f45"], [1, "#07101c"]]),
);

/** A road winding over two hills toward a low sun. */
const hills = svg(
  `<rect width="${W}" height="${H}" fill="url(#sky)"/><circle cx="214" cy="104" r="22" fill="#fff1c9" fill-opacity=".9"/>
<path d="M0 130 Q90 78 190 124 T${W} 112 L${W} ${H} L0 ${H} Z" fill="#587a5a"/><path d="M0 164 Q120 112 ${W} 150 L${W} ${H} L0 ${H} Z" fill="#35523f"/>
<path d="M150 ${H} Q120 170 170 150 Q215 134 196 118" fill="none" stroke="#d9c79a" stroke-width="8" stroke-linecap="round"/>`,
  gradient("sky", [[0, "#7fb4dc"], [1, "#f6d8a8"]]),
);

/** A skyline: rooftops of different heights with lit windows. */
const rooftops = svg(
  `<rect width="${W}" height="${H}" fill="url(#sky)"/>${[
    [10, 90, 46],
    [60, 60, 40],
    [104, 112, 52],
    [160, 74, 36],
    [200, 48, 44],
    [248, 98, 62],
  ]
    .map(
      ([x, y, w]) =>
        `<rect x="${x}" y="${y}" width="${w}" height="${H - (y ?? 0)}" fill="#1a1d29"/>${[0, 1, 2, 3]
          .map((row) => `<rect x="${(x ?? 0) + 8}" y="${(y ?? 0) + 10 + row * 20}" width="6" height="8" fill="#ffd77a" fill-opacity="${row % 2 === 0 ? 0.85 : 0.35}"/>`)
          .join("")}`,
    )
    .join("")}`,
  gradient("sky", [[0, "#3a2b57"], [1, "#e58a6f"]]),
);

const swatches = (colors: string[]) =>
  svg(colors.map((color, index) => `<rect x="${(index * W) / colors.length}" width="${W / colors.length + 1}" height="${H}" fill="${color}"/>`).join(""));

const grain = (frequency: number, tint: string, octaves = 2) =>
  svg(
    `<rect width="${W}" height="${H}" fill="${tint}"/><rect width="${W}" height="${H}" filter="url(#noise)" opacity=".85"/>`,
    `<filter id="noise" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency="${frequency}" numOctaves="${octaves}" seed="7"/><feColorMatrix type="saturate" values="0"/></filter>`,
  );

const weave = svg(
  `<rect width="${W}" height="${H}" fill="#cbb994"/><path d="${Array.from({ length: 34 }, (_, i) => `M${i * 10} 0 V${H}`).join(" ")}" stroke="#8d7a55" stroke-width="3" stroke-opacity=".7"/><path d="${Array.from({ length: 21 }, (_, i) => `M0 ${i * 10} H${W}`).join(" ")}" stroke="#f1e4c0" stroke-width="3" stroke-opacity=".6"/>`,
);

export const POOLS: Record<string, DemoPicture[]> = {
  Composition: [
    { id: "composition-harbor", role: "Composition", name: "Harbor at night", purpose: "Keeps the quay and lighthouse layout", src: harbor },
    { id: "composition-hills", role: "Composition", name: "Road over hills", purpose: "Keeps the winding road and rolling horizon", src: hills },
    { id: "composition-rooftops", role: "Composition", name: "City rooftops", purpose: "Keeps the stepped skyline", src: rooftops },
  ],
  Palette: [
    { id: "palette-dusk", role: "Palette", name: "Dusk amber", purpose: "Warm dusk colours from plum to amber", src: swatches(["#2b1b3d", "#7a3b5e", "#d8645a", "#f2a65a", "#f7e0a3"]) },
    { id: "palette-sea-glass", role: "Palette", name: "Sea glass", purpose: "Cool greens and pale glass", src: swatches(["#0e2a2f", "#1f5a5a", "#3f8f86", "#8fc7b5", "#e1f1e6"]) },
    { id: "palette-slate-rust", role: "Palette", name: "Slate and rust", purpose: "Grey slate with a rust accent", src: swatches(["#1d232b", "#46505c", "#8b97a3", "#c4673a", "#f0c9a8"]) },
  ],
  Texture: [
    { id: "texture-fine-grain", role: "Texture", name: "Fine film grain", purpose: "Tight, even film grain", src: grain(0.9, "#808080") },
    { id: "texture-canvas", role: "Texture", name: "Canvas weave", purpose: "A visible woven canvas surface", src: weave },
    { id: "texture-rough-paper", role: "Texture", name: "Rough paper", purpose: "Coarse, uneven paper fibre", src: grain(0.05, "#d8cdb6", 3) },
  ],
};

/** The pictures a role can choose from. A role the demo has no pictures for is offered the first of each. */
export function picturesFor(role: string): DemoPicture[] {
  const found = Object.entries(POOLS).find(([name]) => name.toLowerCase() === role.trim().toLowerCase());
  return found ? found[1] : Object.values(POOLS).flatMap((pool) => pool.slice(0, 1));
}

/** What the three-input example would produce: a harbor in dusk colours under film grain. */
export const expectedOutput = svg(
  `<rect width="${W}" height="120" fill="url(#sky)"/><circle cx="92" cy="50" r="15" fill="#ffe3b0"/><rect y="120" width="${W}" height="80" fill="url(#sea)"/>
<path d="M0 120 L0 150 L88 150 L104 120 Z" fill="#150f1c"/><rect x="208" y="58" width="16" height="62" fill="#f2e2cc"/><path d="M204 58 L228 58 L216 40 Z" fill="#c9503f"/><rect x="211" y="46" width="10" height="8" fill="#ffd77a"/>
<path d="M60 128 h200 M84 140 h150 M110 152 h96" stroke="#f7e0a3" stroke-opacity=".4" stroke-width="2"/><rect width="${W}" height="${H}" filter="url(#noise)" opacity=".35" style="mix-blend-mode:overlay"/>`,
  gradient("sky", [[0, "#2b1b3d"], [0.55, "#d8645a"], [1, "#f2a65a"]]) +
    gradient("sea", [[0, "#7a3b5e"], [1, "#1c0f26"]]) +
    `<filter id="noise" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".9" numOctaves="2" seed="3"/><feColorMatrix type="saturate" values="0"/></filter>`,
);
