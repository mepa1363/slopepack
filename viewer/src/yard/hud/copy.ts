// Every user-facing string of the Yard HUD, keyed (UI guide §7). A string the HUD shows that is not
// here is a bug (tests/viewer/test_hud_copy.py scans the views). Sentence case, active verbs,
// homeowner words: engine names stay in code and in the Precise panel. Functions take the variable
// part only; numbers are formatted by format.ts, never here.

// Status badges (UI guide §6.2)
export const badgeMeasured = "Measured";
export const badgeConfirmed = "You confirmed";
export const badgeEstimated = "Estimated";
export const badgeDesigned = "Your design";
export const badgeNotConfirmed = "Not confirmed";
export const badgeIdeaOnly = "Idea only";
export const badgeAiImpression = "AI impression, not to scale";
export const badgePreview = "Checking…";

// Check results, in words next to the glyph (colour is never the only signal)
export const resultPass = "Looks fine";
export const resultWarning = "Check this";
export const resultFail = "Needs attention";
export const resultUnknown = "Not known";

// Chip state (UI guide §5.7)
export const stateChecking = "checking…";
export const stateChecked = "checked";

// Unknown values: the word, never a dash or a zero
export const rangeNotKnown = "(range not known)";
export const sigmaNotKnown = "(± not known)";
export const noReason = "no reason given";
export const unknown = (reason: string): string => `Not known: ${reason}`;
export const plusMinus = (value: string, sigma: string, unit: string): string => `${value} ± ${sigma} ${unit}`;
export const likely = (lo: string, hi: string, unit: string): string => `likely ${lo} to ${hi} ${unit}`;

// Vocabulary (UI guide §7)
export const soilDug = "Soil dug out";
export const soilFilled = "Soil filled in";
export const chipDig = "Dig";
export const chipFill = "Fill";
export const balanced = "Balanced: the soil you dig out fills the low side, so nothing is trucked away.";
export const haulAway = (volume: string): string => `About ${volume} of extra soil to truck away.`;
export const haulIn = (volume: string): string => `About ${volume} of extra soil to bring in.`;
export const toolTerrace = "Level terrace";
export const objectTerrace = "Lawn terrace";
export const gentleEdge = "Gentle slope edge";
export const moundOrSwale = "Mound or swale";
export const roughSketch = "Rough sketch (idea only)";
export const levelHeight = "Height (above the lowest corner of the lot)";
export const showSteep = "Show how steep";
export const showDigFill = "Show dig and fill";
export const cameraOrbit = "Look around";
export const cameraPlan = "From above";
export const cameraWalk = "Walk";
export const permitHeight = "the height where Calgary usually asks for a permit";
export const optionName = (letter: string): string => `Option ${letter}`;
export const changeWord = "change";
export const makeItReal = "Make it real";
export const makeThePicture = "Make the picture";

// Truth chip popover (M2-07)
export const chipLabelStatus = "Status";
export const chipLabelSource = "Source";
export const chipLabelMethod = "Method";
export const chipAriaLabel = (words: string, text: string): string => `${words}: ${text}`;

// Time bar (UI guide §5.10)
export const timeBarLabel = "Sun and shadow";
export const timeBarDate = "Date";
export const timeBarTime = "Time of day";
export const timeBarNoSun = "The sun is not shown: this lot's coordinates are not in the expected system.";
export const sunBelowHorizon = "The sun is below the horizon.";
export const sunLow = "The sun is low, so shadow lengths are less certain.";

// HUD shell (M2-10, UI guide §5.1-5.3)
export const verbShape = "Shape";
export const verbBuild = "Build";
export const verbPlant = "Plant";
export const verbPaint = "Paint";
export const verbLight = "Light";
export const verbCompare = "Compare";
export const optionsNavLabel = "Design options";
export const verbsNavLabel = "What to do";
export const optionNew = "New option";
export const undo = "Undo";
export const redo = "Redo";
export const exportForContractor = "Export for a contractor";
export const wordmark = "slopepack";

// Sun hours and plant fit (M4-10). The hours are a model of the sun with crowns drawn opaque, so they are `inferred`.
export const sunHoursTitle = "Hours of direct sun";
export const sunHoursMethod = "Estimated from the sun's path on the chosen day in 15-minute steps. The ground, the house and the tree crowns block the sun; crowns are treated as solid, so leafy trees cast a little less shade than shown. Where the sun's path leaves the mapped area, we show a range.";
export const sunFitPass = (hours: string, need: string): string => `About ${hours} of sun a day here, which suits a plant that wants ${need}. This is an estimate, not a guarantee.`;
export const sunFitWarning = (hours: string, need: string): string => `About ${hours} of sun a day here, which does not suit a plant that wants ${need}. This is an estimate, not a guarantee.`;
export const sunFitUnknown = "Not known: the sun at this spot is not certain enough to say.";
export const sunNeedFull = "full sun";
export const sunNeedPart = "part sun";
export const sunNeedShade = "shade";



// History scrubber (M6-05, UI guide §5.14)
export const historyLabel = "History";
export const historyDot = (n: number, who: string, applied: boolean): string => `Change ${n}, ${who}${applied ? "" : ", undone"}`;
export const historyWho = (origin: string): string =>
  ({ hand: "by you", chat: "from chat", template: "from a starter idea", migration: "from an older version" })[origin] ?? "from an unknown source";
export const historyStart = "Start";
export const historyScrub = "Show the design after this many changes";
// Compare (M6-02, UI guide §5.15)
export const compareTitle = "Compare your options";
export const compareRowLabel = (key: string): string =>
  ({
    soil: "Soil to add", usable: "Usable area", checks: "Checks", cut: "Soil to dig out", fill: "Soil to fill in",
    wallLength: "Wall length", wallHeight: "Tallest wall", wallFace: "Wall face area", steps: "Steps",
  })[key] ?? key;
export const compareFootnote = "Each one was checked against your real slope. Soil amounts are ranges, not single numbers. A value that is not known says why.";
export const compareRunChecks = "run the checks again to see this";
export const wallFaceNotComputed = "the wall face area is not worked out yet";
export const stepsNotChecked = "steps are not checked yet";
export const compareNoOption = (letter: string): string => `Option ${letter} is not in these checks.`;
export const countPass = (n: number): string => `${n} pass`;
export const countFail = (n: number): string => `${n} fail`;
export const countUnknown = (n: number): string => `${n} unknown`;
export const noChecksYet = "No checks yet";
// Option ribbons (M6-01, UI guide §5.2)
export const optionMenuLabel = (letter: string): string => `Options for ${letter}`;
export const optionRename = "Rename";
export const optionDuplicate = "Duplicate";
export const optionDelete = "Delete";
export const optionNoFreeSlot = "There are already three options (A, B and C). Delete one first.";
export const optionDeleted = (letter: string): string => `Option ${letter} deleted.`;
export const optionUndoDelete = "Undo";
export const optionCopyName = (name: string): string => Array.from(`${name} copy`).slice(0, 256).join("");
export const optionNeedsName = "An option needs a name.";

// Sound toggle (M4-11)
export const soundOn = "Sound on";
export const soundOff = "Sound off";
