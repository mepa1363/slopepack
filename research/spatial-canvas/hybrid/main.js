const study = new URLSearchParams(location.search).get("study") || "site";
window.studyResult = {};
const status = document.querySelector("#status");
try {
  if (new URLSearchParams(location.search).has("memory"))
    await import("webgl-memory");
  if (study === "site") await (await import("./native.js")).runNative();
  else {
    document.querySelector("#nativeControls").style.display = "none";
    if (study === "park") await (await import("./park.js")).park();
    else if (study === "review") await (await import("./semantic.js")).review();
    else await (await import("./map.js")).runMap(study);
  }
  window.studyResult.ready = true;
} catch (error) {
  status.textContent = error.message;
  window.studyResult.error = error.stack || error.message;
  console.error(error);
}
