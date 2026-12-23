export type IconName = "start" | "import" | "organize" | "ledger" | "analytics" | "refresh" | "menu";

const SVG_NS = "http://www.w3.org/2000/svg";

/** Hand-drawn 24-unit line icons. Each sits beside a text label, so it is hidden from assistive tech. */
const PATHS: Record<IconName, string[]> = {
  start: ["M5 21V4h11l-1.5 4L16 12H5"],
  import: ["M12 3v12", "M8 11l4 4 4-4", "M4 17v3h16v-3"],
  organize: ["M3 12V3h9l9 9-9 9z", "M7.5 7.5h.01"],
  ledger: ["M4 6h16", "M4 12h16", "M4 18h10"],
  analytics: ["M12 3v9h9", "M21 12a9 9 0 1 1-9-9"],
  refresh: ["M20 11a8 8 0 1 0-2.3 5.7", "M20 4v7h-7"],
  menu: ["M4 7h16", "M4 12h16", "M4 17h16"],
};

export function icon(name: IconName): SVGSVGElement {
  const svg = document.createElementNS(SVG_NS, "svg");
  svg.setAttribute("viewBox", "0 0 24 24");
  svg.setAttribute("width", "18");
  svg.setAttribute("height", "18");
  svg.setAttribute("fill", "none");
  svg.setAttribute("stroke", "currentColor");
  svg.setAttribute("stroke-width", "1.5");
  svg.setAttribute("stroke-linecap", "round");
  svg.setAttribute("stroke-linejoin", "round");
  svg.setAttribute("aria-hidden", "true");
  svg.setAttribute("focusable", "false");
  for (const d of PATHS[name]) {
    const path = document.createElementNS(SVG_NS, "path");
    path.setAttribute("d", d);
    svg.append(path);
  }
  return svg;
}
