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

/** Each palette's five colours, darkest to lightest. The swatches and every illustration draw from the same list. */
const PALETTES: Record<string, string[]> = {
  "palette-dusk": ["#2b1b3d", "#7a3b5e", "#d8645a", "#f2a65a", "#f7e0a3"],
  "palette-sea-glass": ["#0e2a2f", "#1f5a5a", "#3f8f86", "#8fc7b5", "#e1f1e6"],
  "palette-slate-rust": ["#1d232b", "#46505c", "#8b97a3", "#c4673a", "#f0c9a8"],
};

export const POOLS: Record<string, DemoPicture[]> = {
  Composition: [
    { id: "composition-harbor", role: "Composition", name: "Harbor at night", purpose: "Keeps the quay and lighthouse layout", src: harbor },
    { id: "composition-hills", role: "Composition", name: "Road over hills", purpose: "Keeps the winding road and rolling horizon", src: hills },
    { id: "composition-rooftops", role: "Composition", name: "City rooftops", purpose: "Keeps the stepped skyline", src: rooftops },
  ],
  Palette: [
    { id: "palette-dusk", role: "Palette", name: "Dusk amber", purpose: "Warm dusk colours from plum to amber", src: swatches(PALETTES["palette-dusk"] ?? []) },
    { id: "palette-sea-glass", role: "Palette", name: "Sea glass", purpose: "Cool greens and pale glass", src: swatches(PALETTES["palette-sea-glass"] ?? []) },
    { id: "palette-slate-rust", role: "Palette", name: "Slate and rust", purpose: "Grey slate with a rust accent", src: swatches(PALETTES["palette-slate-rust"] ?? []) },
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

/** The picture with this id, in whichever role offers it. */
export function pictureById(id: string): DemoPicture | undefined {
  return Object.values(POOLS).flat().find((picture) => picture.id === id);
}

type Colors = string[];
const at = (colors: Colors, index: number) => colors[index] ?? "#888";

/** The three layouts, each drawn only from the palette's five colours (and black or white for shade and light). */
const SCENES: Record<string, (c: Colors) => { body: string; defs: string }> = {
  "composition-harbor": (c) => ({
    defs: gradient("sky", [[0, at(c, 0)], [1, at(c, 2)]]) + gradient("sea", [[0, at(c, 1)], [1, at(c, 0)]]),
    body: `<rect width="${W}" height="120" fill="url(#sky)"/><circle cx="92" cy="48" r="15" fill="${at(c, 4)}"/>
<rect y="120" width="${W}" height="80" fill="url(#sea)"/>
<path d="M0 120 L0 150 L88 150 L104 120 Z" fill="#000" fill-opacity=".55"/><rect x="208" y="58" width="16" height="62" fill="${at(c, 4)}"/><path d="M204 58 L228 58 L216 40 Z" fill="${at(c, 3)}"/><rect x="211" y="46" width="10" height="8" fill="${at(c, 4)}"/><circle cx="216" cy="50" r="22" fill="${at(c, 4)}" fill-opacity=".14"/>
<path d="M60 128 h200 M84 140 h150 M110 152 h96" stroke="${at(c, 4)}" stroke-opacity=".4" stroke-width="2"/>`,
  }),
  "composition-hills": (c) => ({
    defs: gradient("sky", [[0, at(c, 2)], [1, at(c, 4)]]),
    body: `<rect width="${W}" height="${H}" fill="url(#sky)"/><circle cx="214" cy="104" r="34" fill="${at(c, 4)}" fill-opacity=".35"/><circle cx="214" cy="104" r="20" fill="${at(c, 4)}"/>
<path d="M0 130 Q90 78 190 124 T${W} 112 L${W} ${H} L0 ${H} Z" fill="${at(c, 1)}"/><path d="M0 164 Q120 112 ${W} 150 L${W} ${H} L0 ${H} Z" fill="${at(c, 0)}"/>
<path d="M150 ${H} Q120 170 170 150 Q215 134 196 118" fill="none" stroke="${at(c, 3)}" stroke-width="9" stroke-linecap="round"/>`,
  }),
  "composition-rooftops": (c) => ({
    defs: gradient("sky", [[0, at(c, 1)], [1, at(c, 3)]]),
    body: `<rect width="${W}" height="${H}" fill="url(#sky)"/><circle cx="260" cy="40" r="16" fill="${at(c, 4)}"/>${[
      [10, 90, 46],
      [60, 60, 40],
      [104, 112, 52],
      [160, 74, 36],
      [200, 48, 44],
      [248, 98, 62],
    ]
      .map(
        ([x = 0, y = 0, w = 0]) =>
          `<rect x="${x}" y="${y}" width="${w}" height="${H - y}" fill="${at(c, 0)}"/>${[0, 1, 2, 3]
            .map((row) => `<rect x="${x + 8}" y="${y + 10 + row * 20}" width="6" height="8" fill="${at(c, 4)}" fill-opacity="${row % 2 === 0 ? 0.9 : 0.4}"/>`)
            .join("")}`,
      )
      .join("")}`,
  }),
};

/** The surface a texture picture lays over the scene. */
const SURFACES: Record<string, () => { body: string; defs: string }> = {
  "texture-fine-grain": () => ({
    defs: `<filter id="fine" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".85" numOctaves="2" seed="11"/><feColorMatrix type="saturate" values="0"/></filter>`,
    body: `<rect width="${W}" height="${H}" filter="url(#fine)" opacity=".3" style="mix-blend-mode:overlay"/>`,
  }),
  "texture-canvas": () => ({
    defs: `<pattern id="weave" width="5" height="5" patternUnits="userSpaceOnUse"><path d="M0 1.2H5" stroke="#000" stroke-opacity=".34" stroke-width="1.4"/><path d="M1.2 0V5" stroke="#fff" stroke-opacity=".28" stroke-width="1.4"/></pattern>`,
    body: `<rect width="${W}" height="${H}" fill="url(#weave)"/>`,
  }),
  "texture-rough-paper": () => ({
    defs: `<filter id="paper" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency=".035" numOctaves="3" seed="5"/><feColorMatrix type="saturate" values="0"/></filter>`,
    body: `<rect width="${W}" height="${H}" filter="url(#paper)" opacity=".6" style="mix-blend-mode:soft-light"/><rect width="${W}" height="${H}" fill="#f4ead6" fill-opacity=".14"/><path d="M20 30 l14 5 M120 60 l18 -4 M250 24 l12 8 M70 150 l16 6 M200 120 l20 -5 M280 170 l-14 6 M40 100 l12 -3" stroke="#fff" stroke-opacity=".3" stroke-width="1.2" stroke-linecap="round"/>`,
  }),
};

export interface IllustrationChoices {
  composition: string | undefined;
  palette: string | undefined;
  /** The texture picture's id; undefined draws the first, and null draws no surface at all because the input was removed. */
  texture: string | null | undefined;
  /** Film grain, 0 to 1; a value outside that or not a number draws none. */
  grain: number;
  /** Varies only the grain's pattern, so a different seed draws a different but alike picture. */
  seed?: number;
}

/**
 * The synthetic picture a set of choices would draw: the composition's layout in the palette's colours, the texture's surface over
 * it, then film grain in proportion to its strength. The same choices always give the same picture; an unchosen role draws as its
 * first picture so the preview can show before every image is picked.
 */
export function illustrate(choices: IllustrationChoices): string {
  const composition = choices.composition && SCENES[choices.composition] ? choices.composition : "composition-harbor";
  const palette = choices.palette && PALETTES[choices.palette] ? choices.palette : "palette-dusk";
  const texture = choices.texture === null ? null : choices.texture && SURFACES[choices.texture] ? choices.texture : "texture-fine-grain";
  const scene = (SCENES[composition] ?? SCENES["composition-harbor"])?.(PALETTES[palette] ?? []);
  const surface = texture === null ? undefined : SURFACES[texture]?.();
  const strength = Number.isFinite(choices.grain) ? Math.min(1, Math.max(0, choices.grain)) : 0;
  const noise = Math.abs(Math.trunc(choices.seed ?? 3)) % 997;
  const film =
    strength === 0
      ? { defs: "", body: "" }
      : {
          defs: `<filter id="film" x="0" y="0" width="100%" height="100%"><feTurbulence type="fractalNoise" baseFrequency="1.6" numOctaves="1" seed="${noise}"/><feColorMatrix type="saturate" values="0"/></filter>`,
          body: `<rect width="${W}" height="${H}" filter="url(#film)" opacity="${(strength * 0.95).toFixed(2)}" style="mix-blend-mode:overlay"/>`,
        };
  return svg((scene?.body ?? "") + (surface?.body ?? "") + film.body, (scene?.defs ?? "") + (surface?.defs ?? "") + film.defs);
}

const SVG_ADDRESS = "data:image/svg+xml;charset=utf-8,";

/** The wash a red tint lays over a picture: strong enough to read as red at a glance and to show in a count of its red share. */
const RED_WASH = `<rect x="-5000" y="-5000" width="10000" height="10000" fill="#e0262e" fill-opacity=".42"/>`;

/**
 * The same synthetic picture under a red tint: one more layer over everything it draws. A picture that is not one of the demo's
 * own inline drawings is returned as it is.
 */
export function tinted(src: string): string {
  if (!src.startsWith(SVG_ADDRESS)) return src;
  const drawing = decodeURIComponent(src.slice(SVG_ADDRESS.length));
  const end = drawing.lastIndexOf("</svg>");
  if (end < 0) return src;
  return `${SVG_ADDRESS}${encodeURIComponent(drawing.slice(0, end) + RED_WASH + drawing.slice(end))}`;
}
