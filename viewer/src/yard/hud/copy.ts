import type { ObjectKind, PaintClass } from "../catalog/kinds.ts";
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

// Growth ribbon (M4-09, UI guide §5.10)
export const growthTitle = "See the plants";
export const growthNow = "Now";
export const growthYears = (years: number): string => `In ${years} years`;
export const growthMonthLabel = "Month";
export const growthNote = "Trees we measured stay as they are. Only the plants you add grow.";
// Drawing review (M5-01). The engine writes the headline, the corrections and the flags: they are shown as written.
export const drawReview = "Your drawing";
export const drawChanges = "What the clean-up did";
export const drawChoice = "Shape to use";
export const drawUseCleaned = "Use cleaned shape";
export const drawKeepStroke = "Keep my stroke";
export const drawNoChanges = "The clean-up changed nothing.";
export const drawKind = (kind: string): string =>
  ({ deck: "deck", pergola: "pergola", fire_pit: "fire pit", planting: "planting bed", fence: "fence" })[kind] ?? kind.replaceAll("_", " ");
/** `kinds` is the engine's allowed list, already turned into words by the caller ("deck, pergola or fence"). */
export const drawCanBe = (kinds: string): string => `This can be a ${kinds}.`;

// Sun hours and plant fit (M4-10). The hours are a model of the sun with crowns drawn opaque, so they are `inferred`.
export const sunHoursTitle = "Hours of direct sun";
export const sunHoursMethod = "Estimated from the sun's path on the chosen day in 15-minute steps. The ground, the house and the tree crowns block the sun; crowns are treated as solid, so leafy trees cast a little less shade than shown. Where the sun's path leaves the mapped area, we show a range.";
export const sunFitPass = (hours: string, need: string): string => `About ${hours} of sun a day here, which suits a plant that wants ${need}. This is an estimate, not a guarantee.`;
export const sunFitWarning = (hours: string, need: string): string => `About ${hours} of sun a day here, which does not suit a plant that wants ${need}. This is an estimate, not a guarantee.`;
export const sunFitUnknown = "Not known: the sun at this spot is not certain enough to say.";
export const sunNeedFull = "full sun";
export const sunNeedPart = "part sun";
export const sunNeedShade = "shade";
// Photo overlay (M7-03, ADR 0026): the design drawn over the homeowner photo is an illustration
export const photoIllustrative = "Illustrative";
export const photoNoMatch = "The photo does not match the model well enough to draw the design over it.";

// Chat (M6-04, UI guide §5.17)
export const chatTitle = "Describe a change";
export const chatOff = "Chat is off here.";
export const chatStale = "That change no longer fits your design, so it was not applied. Ask again.";
export const chatAccept = "Accept";
export const chatReject = "Reject";
export const chatGhostNote = "Shown as a ghost. Nothing changes until you accept.";
export const chatNotChecked = "Not checked yet. Accept it, then run the checks.";
export const chatSend = "Send";
export const chatConsent = "Send my message to Anthropic to read it";
export const chatPlaceholder = "Describe a change";
export const chatChooseOption = "Choose an option first.";
export const chatPending = (added: number, changed: number, removed: number): string =>
  `This adds ${added}, changes ${changed} and removes ${removed}.`;
// Height exaggeration (UI guide §3.4): the corner tag while it is on, and the view-menu control.
export const heightsTag = (factor: number): string | null => (factor === 1 ? null : `heights × ${factor}`);
export const exaggerationLabel = "Make slopes easier to see";


// Precise panel (M4-05, UI guide §5.13)
export const preciseTitle = "Precise";
export const preciseEngineNotKnown = "the engine has not answered yet";
export const preciseLabelSource = "Source";
export const preciseLabelMethod = "Method";
export const preciseLabelDate = "Date";
export const preciseLabelStatus = "Status";
export const preciseLabelSigma = "Height uncertainty";
export const preciseApply = "Apply";
export const handleRotate = "Turn it";
export const handleResize = "Stretch this side";
export const handleHeight = "Raise or lower it";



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
export const chatWhatIsSent = "What is sent";

// Catalogue drawer (M4-01, UI guide §5.4)
export const catalogueLabel = (verb: string): string => `${verb}: choose something to place`;
export const catalogueEmptyLight = "Light has nothing to place. Use the sun bar to see where the shade falls.";
export const catalogueEmptyCompare = "Compare has nothing to place. Pick two options to see them side by side.";
export const startsAt = (size: string): string => `Starts at ${size}`;
export const startsAtWide = (width: string): string => `Starts ${width} wide`;
export const startsAtTall = (height: string): string => `Starts ${height} tall`;
export const speciesDetail = (height: string, years: number, sun: string): string => `Grows to about ${height} tall in ${years} years. Likes ${sun}.`;
export const catalogueSunFull = "full sun";
export const catalogueSunPart = "part sun";
export const catalogueSunShade = "shade";
export const speciesStarterNote = "These plant sizes are starter values for sketching. Check them with a local nursery before you buy.";
export const paintDetail = "Paint it on the ground";
export const terraceDetail = "A level area cut into the slope";
export const plantingBedName = "Planting bed";
export const plantingBedDetail = "Soil laid over the ground, ready for plants";
const KIND_NAMES: Record<ObjectKind | PaintClass, string> = {
  deck: "Deck", pergola: "Pergola", fire_pit: "Fire pit", planting: "Planting bed", fence: "Fence", planter: "Planter",
  bench: "Bench", shed_pad: "Shed pad", play_area: "Play area",
  lawn: "Lawn", mulch: "Mulch", gravel: "Gravel", pavers: "Pavers", flagstone: "Flagstone", soil: "Bare soil",
};
/** The plain name of an object kind or paint class; an unlisted one shows as given, so a gap is visible. */
export const kindName = (kind: string): string => (KIND_NAMES as Record<string, string>)[kind] ?? kind;

// Sound toggle (M4-11)
export const soundOn = "Sound on";
export const soundOff = "Sound off";

export const cameraSwitchLabel = "Camera";
// Look toggle (M9-02): Stylized is the default; the realistic look is an owner choice
export const lookRealistic = "Realistic look";
export const lookLoading = "Loading the realistic look…";
export const lookFailed = "The realistic look did not load. Staying with the stylized look.";

// Measure tool (M2-15)
export const measureTool = "Measure";
export const measureSecondPoint = "Click a second point";
export const measureDistance = "Distance across";
export const measurePointA = "Point A height above the site origin";
export const measurePointB = "Point B height above the site origin";
export const measureRise = "Height difference";
export const measureSlope = "Slope";
export const measureResult = "Measurement";
export const measureDistanceMethod = "Straight line between the two points you picked";
export const measureReadoutFailed = "The measurement readout could not load.";
export const measureRiseMethod = "Point B minus point A, bilinear on the full-resolution ground; uncertainty is the root sum of the two ends";
export const measureSlopeMethod = "Rise divided by the straight horizontal distance; uncertainty from the rise";
// Yard app (APP-01)
export const appNoProject = "Open a project in Studio first, then come back to the yard.";
export const appVerbComingSoon = "This part of the yard is not ready yet.";
export const appSiteNotReady = "Build this project's site model in Studio first, then come back to the yard.";
export const appLoadFailed = "The design could not be loaded.";
export const viewportLost = "The 3D view stopped. It is coming back.";
export const viewportGaveUp = "The 3D view could not be restored. Reload the page.";
export const lightPanelPlaceholder = "Light settings arrive here.";
export const optionRenamePrompt = "Name this option";

// Yard app: save status and starters (APP-02)
export const saveSaved = "Saved";
export const saveDirty = "Changes waiting";
export const saveSaving = "Saving";
export const saveRetrying = "Trying again";
export const saveOffline = "Offline. Your changes are kept on this computer.";
export const starterHeading = "Ideas to start from";
export const starterUse = "Use this idea";
export const starterFailed = "That idea no longer fits this option. Ask again for fresh ideas.";
export const starterSkip = "Start from nothing";

// Compare surface (SURF-compare): the verb panel that holds Compare, History and Chat.
export const compareChecksMissing = "These options have not been checked yet.";
export const compareChecksStale = "The design changed after these numbers were worked out. Run the checks again for new numbers.";
export const compareNeedTwo = "Add a second option to compare.";
export const compareLeft = "First option";
export const compareRight = "Second option";
export const compareChecksFailed = "The check numbers could not be loaded.";
export const chatWorking = "Working on your change";
export const chatTimedOut = "The change took too long to work out. Try again.";
export const chatFailed = "The change could not be worked out. Nothing was changed.";
export const chatChecking = "Checking whether chat is available";

// Build and Plant surfaces (SURF-build)
export const placeKind = (name: string): string => `Place ${name.toLowerCase()}`;
export const ghostHint = "Drag on the yard to move it and R to turn it, then press the button.";
export const ghostCancel = "Cancel";
export const buildPickPrompt = "Pick something from the list, then drag on the yard.";
export const siteNotLoaded = "The yard is not loaded yet, so nothing can be placed.";
export const designListLabel = "In your design";
export const designRowObject = (name: string, option: string): string => `${name}, option ${option}`;
export const designRowPlants = (name: string, count: number): string => `${name}: ${count} planted`;
export const removeItem = "Remove";
export const plantModeLabel = "How to plant";
export const plantOne = "One plant";
export const plantHedge = "Hedge along a line";
export const plantFillBed = "Fill a planting bed";
export const plantPickPrompt = "Pick a plant from the list first.";
export const plantHedgeHint = "Drag a line on the yard.";
export const plantOneHint = "Tap the yard to plant one.";
export const plantBedHint = "Tap a planting bed to fill it.";
export const plantBedNone = "Place a planting bed in Build first.";
export const plantSpacingNote = (spacing: string): string => `Starts at ${spacing} apart. This is a starting size, not a rule.`;
export const sunMapShow = "Show hours of sun";
export const sunMapWorking = "Working out the sun…";
export const sunMapHouseUnknown = "Not known: the height of the house is missing, so the sun map cannot run.";
export const sunMapFailed = "The sun map did not run.";
export const plantSunChip = (name: string): string => `Sun fit for ${name}`;
const MONTH_NAMES = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
export const monthName = (i: number | string): string => MONTH_NAMES[(((Number(i) || 0) % 12) + 12) % 12];
export const sunHoursRange = (low: string, high: string): string => `${low} to ${high} hours`;
export const sunProvenanceTitle = (source: string, method: string): string => `${source}. ${method}`;
export const sunFitChipMonth = (name: string, month: string): string => `${name} in ${month}`;
// Light verb (SURF-light): sun readout, Make it real and the photo overlay
export const sunAt = (altitude: string, azimuth: string): string => `Sun ${altitude}° above the horizon, ${azimuth}° clockwise from north.`;
export const sunPlaceUnknown = timeBarNoSun;
export const makeItRealTitle = "Make it real";
export const makeItRealIntro = "Make one AI picture of this view. It is an impression: it never changes your plan, checks or exports.";
export const makeItRealAsk = "Make it real…";
export const makeItRealPrice = (price: string, left: number): string => `This picture costs ${price}. Pictures left in this project: ${left}.`;
export const makeItRealConfirm = "Make the picture";
export const notNow = "Not now";
export const tryAnotherPicture = "Try another picture";
export const makeItRealMaking = "Making the picture…";
export const makeRealNoPictures = "This project has no pictures left. Nothing was sent and nothing was charged.";
export const makeRealNoPasses = "This device could not draw the depth and object passes the picture needs. Nothing was sent.";
export const makeRealNoObjectsInView = "No deck, pergola, fire pit, bed or fence is in view. Turn the view towards what you built. Nothing was sent.";
export const makeRealNeedsPerspective = "Make it real needs a view with perspective. Switch from Plan to Look around or Walk. Nothing was sent.";
export const makeRealFlatOnly = "Make it real needs the ground drawn at true height. Set the height exaggeration to 1. Nothing was sent.";
export const makeRealNotIllustrative = "The picture did not come back marked as an impression, so it is not shown.";
export const makeRealFailed = "The picture could not be made. Nothing was sent.";
export const makeRealFailedAfterSend = "The picture could not be shown. It may have been made and charged: check the pictures left before trying again.";
export const makeRealSends = "Sent to the picture service: a depth drawing, a short description of the objects and the camera view.";
export const makeRealAgree = "I agree to send this";
export const makeRealImageAlt = "AI impression of the design, not to scale";
export const photoAdd = "Add a photo of the yard";
export const photoTitle = "Photo overlay";
export const photoFocalUnknown = "The photo does not say what lens took it, so the view cannot be matched yet.";
export const photoFocal = (px: string): string => `Lens from the photo: about ${px} pixels.`;
export const photoUltraWide = "This looks like an ultra-wide lens, which cannot be matched.";
export const photoNeedsPoints = "To draw the design over the photo, match at least five spots: tap a spot on the photo, then the same spot on the ground in the 3D view.";
export const photoPairPrompt = "Now tap the same spot on the ground in the 3D view. Escape drops this spot.";
export const photoPairNext = "Tap a spot on the photo.";
export const photoPairOffGround = "That tap missed the ground. Tap the same spot on the 3D view again.";
export const photoPairCount = (n: number, min: number): string => `${n} of ${min} spots matched.`;
export const photoUndoPoint = "Undo last spot";
export const photoMatch = "Match the photo";
export const photoNeedsOption = "Make an option first (New option), then match the photo to it.";
export const photoMatching = "Matching…";
export const photoMatchFailed = "The photo could not be matched. Nothing was drawn.";
export const photoOverlayAlt = "Your photo, with matched spots";
export const photoHeldOut = (error: string, gate: string): string => `Held-out error ${error} px; the limit is ${gate} px.`;
export const photoNotUsable = "The photo could not be read. Choose a JPEG photo.";
export const photoStatusUnknown = "Not known";
// Paint surface (SURF-paint). Engine sentences (the drawing report, a refusal) are shown as the engine wrote them.
export const paintToolsLabel = "Paint tools";
export const paintToolDraw = "Draw a shape";
export const paintToolBrush = "Brush";
export const paintDrawHint = "Press on the yard, draw the outline and let go. Escape stops.";
export const paintBrushHint = "Press on the yard and drag to paint. Escape stops.";
export const paintChecking = "Cleaning up your drawing...";
export const paintCheckFailed = "The drawing could not be checked. Draw it again.";
export const paintUseLabel = "What is it?";
export const paintUse = (use: string): string =>
  ({ bed: "Planting bed", path: "Path", patio: "Patio", lawn: "Lawn", fence: "Fence" })[use] ?? use;
export const paintUseLater = "Paths, planting beds and fences drawn here arrive later. Make it a patio or a lawn for now.";
export const paintNeedsClosed = "That outline is open. Draw it again and finish where you started to make a patio or a lawn.";
export const paintDrawAgain = "Draw again";
export const paintClassLabel = "Ground";
export const paintRadius = "Brush size";
export const paintRadiusValue = (metres: number): string => `${metres} m`;
export const paintSummary = (names: string): string => `On the ground: ${names}.`;
export const paintNothing = "Nothing painted yet.";
export const paintNoGround = "The ground is still loading. Painting starts when it is ready.";
export const paintDesign = "Paint and drawn shapes are part of your design. They do not change the measured ground.";
export const paintBrushMissed = "That stroke did not touch the ground. Paint on the terrain and try again.";

// Yard app ground (APP-03)
export const probeArm = "Pick a spot on the ground";
export const probeLabel = "Picked ground";
export const probeNone = "Nothing picked yet.";

// Shape surface (M3-11b)
export const shapeToolsLabel = "Shape tools";
export const shapeToolPad = "Level terrace";
export const shapeToolBrush = "Rough sketch (idea only)";
export const shapePadHint = "Drag a rectangle, or click the corners and finish on the first one.";
export const shapeBrushHint = "Draw a stroke to raise or lower the ground as an idea. It is not part of any check.";
export const shapeBrushMode = (mode: "raise" | "lower"): string => (mode === "raise" ? "Raise" : "Lower");
export const shapeBrushModeLabel = "Raise or lower";
export const shapeRadiusLabel = "Brush size";
export const shapeStrengthLabel = "How much";
export const shapeStrengthValue = (metres: number): string => `${metres} m`;
export const shapeNoOption = "Add an option to start shaping.";
export const shapePadsLabel = "Terraces in this option";
export const shapePadName = (n: number): string => `Terrace ${n}`;
export const shapeLevelLabel = "Terrace level";
export const shapeLevelUp = "Raise the terrace 5 cm";
export const shapeLevelDown = "Lower the terrace 5 cm";
export const shapeLevelDrag = "Drag to set the level";
export const shapeLevelReadout = (height: string): string => `Level ${height}`;
export const shapeEdgesLabel = "Edges";
export const shapeEdgeWall = (name: string): string => `${name} edge: retaining wall`;
export const shapeEdgeSlope = (name: string): string => `${name} edge: gentle slope`;
export const shapeOverlaysLabel = "Show on the ground";
export const shapeShowContours = "Show contours";
export const shapeShowWater = "Show which way water runs";
export const shapeNeedsSigma = "Not available: the ground's accuracy is not known.";
export const shapeCheck = "Check with the engine";
export const shapeChecking = "Checking…";
export const shapeChecked = "Checked by the engine";
export const shapeStale = "Changed since the last check: numbers are previews";
export const shapeNothingToCheck = "Draw a terrace first.";
export const shapeCut = "Dig";
export const shapeFill = "Fill";
export const shapeWall = (name: string): string => `Wall on the ${name} edge`;
export const wallNeedsPermit = "needs a permit / professional review";
export const wallPermitUnknown = "permit rule not known";
export const conceptExcluded = "concept: excluded from checks";
export const shapeTooShort = "Draw a longer stroke: it needs at least two points.";
export const shapeNoGround = "The ground is still loading. Shaping starts when it is ready.";
export const shapeFinish = "Close the outline";
export const shapeNoGroundUnder = "There is no ground under that shape to level a terrace on.";
export const shapeProblemCorners = "A terrace needs at least three corners.";
export const shapeProblemSimplify = "Simplify the outline: a terrace has at most 80 edges.";
export const shapeProblemNoArea = "That outline has no area.";
export const shapeProblemCrosses = "That outline crosses itself.";
export const shapeEdgeNoData = "no ground data along this edge";
export const shapeEngineNoAnswer = "The engine could not answer.";
export const shapeCheckUnfinished = "The check did not finish.";
export const shapeCheckTooLong = "The check is taking too long. Try again in a moment.";
export const shapeSaveFirst = "Your changes are not saved yet. Try the check again in a moment.";
export const shapeStaleCheck = "The design changed while it was being checked. Check again.";
// Refusals from the Build and Plant controllers (shown in the panel, never lost in the console)
export const objectNotInDesign = "That object is not in this design.";
export const notBuildable = (kind: string): string => `\`${kind}\` is not something that can be built.`;
export const movePointerFirst = "Move the pointer over the yard before placing.";
export const noSuchHandle = "This object has no such handle.";
export const pickPlantFirst = "Pick a plant first.";
export const notInCatalogue = (id: string): string => `\`${id}\` is not in the species catalogue.`;
export const hedgeTooShort = "Drag a longer line for a hedge.";
export const tapInsideBed = "Tap inside a planting bed.";

// Shape line tools (path, steps, mound or swale)
export const shapeToolPath = "Path";
export const shapeToolSteps = "Steps";
export const shapePathHint = "Draw the centre of the path.";
export const shapeStepsHint = "Draw the steps from the low end to the high end.";
export const shapeBermHint = "Draw the centre of a mound. A height below zero is a swale.";
export const shapePathWidthLabel = "Path width";
export const shapeStepsWidthLabel = "Step width";
export const shapeBermHeightLabel = "Height";
export const shapeBermWidthLabel = "Width";
export const shapeRegrade = "Flatten across the path";
