import type { NdviRampStop } from "@/services/fieldData";

// Fallback ramp matching api.satellite.sentinel.NDVI_RAMP before the series loads.
export const DEFAULT_NDVI_RAMP: readonly NdviRampStop[] = [
  { value: -0.2, color: "#5f6f7a" },
  { value: 0.0, color: "#7f5f3f" },
  { value: 0.1, color: "#9c7a4f" },
  { value: 0.2, color: "#bfa064" },
  { value: 0.3, color: "#d4c27a" },
  { value: 0.4, color: "#b9c46a" },
  { value: 0.5, color: "#8fb35a" },
  { value: 0.6, color: "#62994a" },
  { value: 0.7, color: "#3f833f" },
  { value: 0.8, color: "#276b35" },
  { value: 0.9, color: "#15532a" },
  { value: 1.0, color: "#0b3d1f" },
];

function parseHex(hex: string): [number, number, number] {
  const clean = hex.replace("#", "");
  return [
    parseInt(clean.slice(0, 2), 16),
    parseInt(clean.slice(2, 4), 16),
    parseInt(clean.slice(4, 6), 16),
  ];
}

function toHex(r: number, g: number, b: number): string {
  const part = (n: number) =>
    Math.max(0, Math.min(255, Math.round(n)))
      .toString(16)
      .padStart(2, "0");
  return `#${part(r)}${part(g)}${part(b)}`;
}

/** Linearly interpolate an NDVI value along the ordered color ramp. */
export function ndviColor(
  value: number,
  ramp: readonly NdviRampStop[] = DEFAULT_NDVI_RAMP,
): string {
  const stops = ramp.length > 0 ? ramp : DEFAULT_NDVI_RAMP;
  if (value <= stops[0].value) return stops[0].color;
  const last = stops[stops.length - 1];
  if (value >= last.value) return last.color;

  for (let i = 0; i < stops.length - 1; i++) {
    const a = stops[i];
    const b = stops[i + 1];
    if (value >= a.value && value <= b.value) {
      const span = b.value - a.value;
      const t = span > 0 ? (value - a.value) / span : 0;
      const [ar, ag, ab] = parseHex(a.color);
      const [br, bg, bb] = parseHex(b.color);
      return toHex(ar + (br - ar) * t, ag + (bg - ag) * t, ab + (bb - ab) * t);
    }
  }
  return last.color;
}

/** Neutral canopy label that does not assume a specific crop growth stage. */
export function ndviLabel(value: number): string {
  if (value < 0.15) return "Bare soil";
  if (value < 0.3) return "Emerging";
  if (value < 0.5) return "Developing canopy";
  if (value < 0.7) return "Healthy canopy";
  if (value < 0.85) return "Dense canopy";
  return "Very dense canopy";
}

/** CSS linear-gradient from NDVI 0.0 to 1.0 for the HUD legend bar. */
export function ndviLegendGradient(
  ramp: readonly NdviRampStop[] = DEFAULT_NDVI_RAMP,
): string {
  const stops = (ramp.length > 0 ? ramp : DEFAULT_NDVI_RAMP).filter(
    (s) => s.value >= 0 && s.value <= 1,
  );
  if (stops.length < 2) {
    return "linear-gradient(to right, #7f5f3f 0%, #d4c27a 30%, #62994a 60%, #0b3d1f 100%)";
  }
  const parts = stops.map(
    (s) => `${s.color} ${(s.value * 100).toFixed(0)}%`,
  );
  return `linear-gradient(to right, ${parts.join(", ")})`;
}

/** Position of an NDVI value along the 0.0..1.0 legend bar, as 0..100%. */
export function ndviLegendPercent(value: number): number {
  return Math.max(0, Math.min(100, value * 100));
}

/** Choose dark or light foreground text over a ramp swatch for contrast. */
export function isLightRampColor(hex: string): boolean {
  const [r, g, b] = parseHex(hex);
  const luminance = (0.299 * r + 0.587 * g + 0.114 * b) / 255;
  return luminance > 0.62;
}
