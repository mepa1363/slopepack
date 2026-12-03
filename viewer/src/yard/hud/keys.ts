// Keyboard 1 to 6 pick a verb (spec §12, plan M4-01). Pure: the caller binds it to keydown.
export const VERB_ORDER = ["shape", "build", "plant", "paint", "light", "compare"] as const;
export type VerbId = (typeof VERB_ORDER)[number];

export const verbForKey = (key: string): VerbId | null => {
  const i = ["1", "2", "3", "4", "5", "6"].indexOf(key);
  return i < 0 ? null : VERB_ORDER[i];
};

/** A key pressed while typing in a field must not switch verbs. */
export const isTypingTarget = (el: { tagName?: string; isContentEditable?: boolean } | null): boolean =>
  !!el && (["INPUT", "TEXTAREA", "SELECT"].includes(el.tagName ?? "") || el.isContentEditable === true);
