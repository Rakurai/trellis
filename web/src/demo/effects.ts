/**
 * The demo's synthetic glass and rain: layers laid over a picture the demo already drew, as the red tint is, so every explored
 * picture derives from its starting picture and differs from it, from the other effects and from the variations of its own effect.
 * Nothing here renders anything: each is one more drawing over the same inline SVG.
 */

const SVG_ADDRESS = "data:image/svg+xml;charset=utf-8,";

/** How a glass distortion looks: reeded ribs, a frost, a wave or smoked glass. */
export type GlassLook = "reeded" | "frosted" | "wavy" | "smoked";

interface Canvas {
  width: number;
  height: number;
}

const canvasOf = (drawing: string): Canvas => {
  const found = /viewBox="0 0 (\d+(?:\.\d+)?) (\d+(?:\.\d+)?)"/.exec(drawing);
  return { width: Number(found?.[1] ?? 320), height: Number(found?.[2] ?? 200) };
};

/** A fresh identifier for each layer, so effects stacked on one picture never share a gradient or filter. */
const nextId = (drawing: string, kind: string) => `fx-${kind}-${drawing.split(`id="fx-${kind}-`).length - 1}`;

/** Lays `layer` over the picture, or returns a picture that is not one of the demo's own drawings as it is. */
function over(src: string, layer: (drawing: string, canvas: Canvas) => string): string {
  if (!src.startsWith(SVG_ADDRESS)) return src;
  const drawing = decodeURIComponent(src.slice(SVG_ADDRESS.length));
  const end = drawing.lastIndexOf("</svg>");
  if (end < 0) return src;
  return `${SVG_ADDRESS}${encodeURIComponent(drawing.slice(0, end) + layer(drawing, canvasOf(drawing)) + drawing.slice(end))}`;
}

const ribs = (id: string, pitch: number, light: number, dark: number) =>
  `<linearGradient id="${id}" gradientUnits="userSpaceOnUse" x1="0" y1="0" x2="${pitch}" y2="0" spreadMethod="repeat"><stop offset="0" stop-color="#fff" stop-opacity="${light * 0.2}"/><stop offset=".45" stop-color="#fff" stop-opacity="${light}"/><stop offset=".55" stop-color="#cfe6f2" stop-opacity="${light}"/><stop offset="1" stop-color="#05121c" stop-opacity="${dark}"/></linearGradient>`;

const GLASS: Record<GlassLook, (id: string, { width, height }: Canvas) => string> = {
  // Clear, ribbed glass: a bright rib and a shadow in every ten units, with a diagonal sheen across it.
  reeded: (id, { width, height }) =>
    `<defs>${ribs(id, 10, 0.36, 0.3)}</defs><rect width="${width}" height="${height}" fill="url(#${id})"/><path d="M0 ${height} L${width * 0.55} 0 L${width * 0.75} 0 L${width * 0.2} ${height} Z" fill="#fff" fill-opacity=".14"/>`,
  // Frosted glass: a milky wash and a fine rib, so the picture reads as seen through a pane.
  frosted: (id, { width, height }) =>
    `<defs>${ribs(id, 4, 0.2, 0.12)}</defs><rect width="${width}" height="${height}" fill="#eef4f8" fill-opacity=".42"/><rect width="${width}" height="${height}" fill="url(#${id})"/>`,
  // Wavy glass: broad horizontal waves of light and shade.
  wavy: (id, { width, height }) => {
    const waves = Array.from({ length: Math.ceil(height / 14) }, (_, row) => {
      const y = row * 14 + 7;
      return `<path d="M0 ${y} Q${width * 0.25} ${y - 9} ${width * 0.5} ${y} T${width} ${y}" fill="none" stroke="${row % 2 === 0 ? "#fff" : "#06202e"}" stroke-opacity="${row % 2 === 0 ? 0.42 : 0.38}" stroke-width="5"/>`;
    }).join("");
    return `<defs><clipPath id="${id}"><rect width="${width}" height="${height}"/></clipPath></defs><rect width="${width}" height="${height}" fill="#3fb6c9" fill-opacity=".2"/><g clip-path="url(#${id})">${waves}</g>`;
  },
  // Smoked glass: a dark pane with broad ribs.
  smoked: (id, { width, height }) =>
    `<defs>${ribs(id, 18, 0.3, 0.2)}</defs><rect width="${width}" height="${height}" fill="#04080c" fill-opacity=".4"/><rect width="${width}" height="${height}" fill="url(#${id})"/>`,
};

/** The picture seen through glass of the given look. */
export const glassed = (src: string, look: GlassLook): string => over(src, (drawing, canvas) => GLASS[look](nextId(drawing, "glass"), canvas));

/** Rain falling across the picture, from a light shower (1) to the strongest (3). */
export function rained(src: string, strength: 1 | 2 | 3): string {
  return over(src, (drawing, { width, height }) => {
    const id = nextId(drawing, "rain");
    const streaks = 55 * strength;
    const lines = Array.from({ length: streaks }, (_, index) => {
      // A fixed pseudo-random scatter, so the same shower always falls the same way.
      const x = (index * 97) % (width + 60);
      const y = (index * 53 + (index % 7) * 31) % height;
      const length = 14 + ((index * 13) % 16);
      return `M${x} ${y - 6} l${-length * 0.22} ${length}`;
    }).join(" ");
    return `<defs><clipPath id="${id}"><rect width="${width}" height="${height}"/></clipPath></defs><rect width="${width}" height="${height}" fill="#2f5f96" fill-opacity="${0.18 + strength * 0.07}"/><g clip-path="url(#${id})"><path d="${lines}" fill="none" stroke="#dcecff" stroke-opacity=".75" stroke-width="${0.9 + strength * 0.35}" stroke-linecap="round"/></g>`;
  });
}

/** What an adaptation lays over a picture: a glass look and a shower of rain, from light (1) to the strongest (3). */
export interface Effects {
  glass?: GlassLook;
  rain?: 1 | 2 | 3;
}

/** The picture with the effects laid over it: rain first, then the glass. No effect returns it as it is. */
export function withEffects(src: string, effects: Effects): string {
  const wet = effects.rain ? rained(src, effects.rain) : src;
  return effects.glass ? glassed(wet, effects.glass) : wet;
}
