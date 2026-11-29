import * as maplibregl from "maplibre-gl";
import workerUrl from "maplibre-gl/dist/maplibre-gl-worker.mjs?url";
maplibregl.setWorkerUrl(workerUrl);
import "maplibre-gl/dist/maplibre-gl.css";
import { GaussianSplatControl } from "maplibre-gl-splat";
import "maplibre-gl-splat/style.css";
import { LidarControl, ElevationProfileExtractor } from "maplibre-gl-lidar";
import "maplibre-gl-lidar/style.css";
const plantUrl = new URL("./assets/plant.splat", import.meta.url).href;
const center = [-114.07, 51.05];

export async function runMap(study) {
  const start = performance.now(),
    lidar = study.startsWith("lidar");
  const MapClass =
    study === "map5"
      ? (await import("maplibre-gl5")).default.Map
      : maplibregl.Map;
  const map = new MapClass({
    container: "view",
    center,
    zoom: 21,
    pitch: 50,
    maxPitch: 80,
    canvasContextAttributes: { antialias: true },
    style: {
      version: 8,
      sources: {},
      layers: [
        {
          id: "ground",
          type: "background",
          paint: { "background-color": "#c3caba" },
        },
      ],
    },
  });
  await map.once("load");
  if (!lidar) {
    const splat = new GaussianSplatControl({ collapsed: true, flyTo: false });
    map.addControl(splat);
    window.mapStudy = { changeZoom: (zoom) => map.jumpTo({ zoom }) };
    const id = await splat.loadSplat(plantUrl, {
      longitude: center[0],
      latitude: center[1],
      altitude: 1.5,
      rotation: [-90, 0, 0],
      scale: 3,
      flyTo: false,
    });
    map.triggerRepaint();
    if (study === "map5") map.jumpTo({ zoom: 19 });
    window.studyResult.placement = splat.getAssetPlacement(id);
    document.querySelector("#status").textContent =
      "OpenGeos Gaussian Splat Control · local blank map";
    document.querySelector("#credit").textContent =
      "Houseplant © Marcel Padilla · CC BY 4.0 · display scale and placement";
  } else {
    const control = new LidarControl({
      collapsed: true,
      autoZoom: false,
      pointSize: 2,
      pickable: true,
      colorScheme: "classification",
    });
    map.addControl(control);
    const url = new URL(
      study === "lidar-native" ? "/nose-native.las" : "/nose.las",
      location.origin,
    ).href;
    const cloud = await control.loadPointCloud(
      new File([await (await fetch(url)).arrayBuffer()], "nose.las"),
    );
    const data = control.getPointCloudData(cloud.id);
    const b = data.bounds;
    if (Math.abs(b.minX) > 180 || Math.abs(b.minY) > 90) {
      control.unloadPointCloud(cloud.id);
      throw new Error("LAS decoder did not resolve the source horizontal CRS");
    }
    const mid = (b.minY + b.maxY) / 2;
    const profile = ElevationProfileExtractor.extract(
      { start: [b.minX, mid], end: [b.maxX, mid], bufferDistance: 0.5 },
      data,
      data.coordinateOrigin,
    );
    control.flyToPointCloud(cloud.id);
    window.studyResult.cloud = {
      count: data.pointCount,
      bounds: b,
      origin: data.coordinateOrigin,
      profileCount: profile.points.length,
      displayOffsetM: control.getZOffset(),
      displayState: control.getState().zOffsetBase,
      profileStatistics: profile.statistics ?? profile.stats,
    };
    window.hideGround = () => {
      control.setClassificationVisibility(2, false);
    };
    document.querySelector("#status").textContent =
      "Nose Hill · " +
      data.pointCount.toLocaleString() +
      " returns · hover Z relative to " +
      (-control.getZOffset()).toFixed(2) +
      " m CGVD2013";
    document.querySelector("#credit").textContent =
      "Contains information licensed under the Open Government Licence – Canada · NRCan Calgary West 2020";
  }
  window.studyResult.loadMs = performance.now() - start;
}
