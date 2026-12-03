// The HUD's two faces (M2-17). The CSS is fonts.css; this only checks they arrived, and says so when they did not.
export const YARD_FACES = ['400 23px "Young Serif"', '400 15px "Atkinson Hyperlegible"', '700 15px "Atkinson Hyperlegible"'] as const;

export interface FontsResult { status: "ready" | "fallback"; missing: string[] }

/** Load the three faces. A face that did not load leaves the system fallback in use: say which, never silently. */
export async function loadYardFonts(fonts: Pick<FontFaceSet, "load"> = document.fonts): Promise<FontsResult> {
  const errors: string[] = [];
  const results = await Promise.all(YARD_FACES.map(async spec => {
    try {
      // document.fonts.check() is true for a family with no @font-face at all, so look at the faces themselves.
      return (await fonts.load(spec)).some(face => face.status === "loaded");
    } catch (error) { errors.push(`${spec}: ${String(error)}`); return false; }
  }));
  const missing = YARD_FACES.filter((_, i) => !results[i]);
  if (missing.length) console.error("HUD fonts did not load; using the system fallback", missing, errors);
  return { status: missing.length ? "fallback" : "ready", missing };
}
