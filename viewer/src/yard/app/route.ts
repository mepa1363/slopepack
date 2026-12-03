// The one switch into the Yard app. No imports: Studio's entry reads it, so it must cost nothing.
export const isYardUi = (search: string): boolean => new URLSearchParams(search).get("ui") === "yard";
