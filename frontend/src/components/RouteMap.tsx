import type { UseQueryResult } from "@tanstack/react-query";
import type { ExpressionSpecification } from "mapbox-gl";
import "mapbox-gl/dist/mapbox-gl.css";
import { useEffect, useMemo, useRef, useState } from "react";
import Map, { Layer, Marker, NavigationControl, Popup, Source } from "react-map-gl/mapbox";
import type { MapMouseEvent, MapRef } from "react-map-gl/mapbox";
import type { HeatmapResponse } from "../api/types";
import type { AnalysisResult } from "../hooks/useHeatmap";
import { LEVELS, ROUTE_COLORS, UNKNOWN_COLOR, isSecretMapboxToken, routeColor } from "../lib/risk";
import { checkpointsGeoJSON, riskSegments, routesBounds, routesGeoJSON } from "../lib/segments";
import { CheckpointPopup } from "./CheckpointPopup";
import { HeatmapLayer } from "./HeatmapLayer";
import { Legend } from "./Legend";

const TOKEN = import.meta.env.VITE_MAPBOX_TOKEN;
const ex = (e: unknown) => e as ExpressionSpecification;
const levelColorExpr = ex(["match", ["get", "level"], ...LEVELS.flatMap((l) => [l.value, l.color]), UNKNOWN_COLOR]);
const routeColorExpr = ex(["match", ["get", "id"], ...Object.entries(ROUTE_COLORS).flat(), "#475569"]);
const INTERACTIVE = ["routes-hit", "cp-other", "cp-selected"];

interface Props {
  result: AnalysisResult | null;
  selectedId: string | null;
  onSelect: (id: string) => void;
  heatmap: UseQueryResult<HeatmapResponse>;
}

export function RouteMap({ result, selectedId, onSelect, heatmap }: Props) {
  const mapRef = useRef<MapRef>(null);
  const [loaded, setLoaded] = useState(false);
  const [popup, setPopup] = useState<{ routeId: string; idx: number } | null>(null);
  const [cursor, setCursor] = useState("");
  const [mapError, setMapError] = useState<string | null>(null);

  const routes = result?.data.routes ?? null;
  const selected = routes?.find((r) => r.id === selectedId) ?? null;

  // Rebuilt only when the analysis changes / a different route is selected.
  const routesFC = useMemo(() => (routes ? routesGeoJSON(routes) : null), [routes]);
  const checkpointsFC = useMemo(() => (routes ? checkpointsGeoJSON(routes) : null), [routes]);
  const segmentsFC = useMemo(() => (selected ? riskSegments(selected) : null), [selected]);

  useEffect(() => setPopup(null), [result?.id]);

  // Zoom to all routes whenever a new analysis arrives.
  useEffect(() => {
    if (!loaded || !routes) return;
    const b = routesBounds(routes);
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    if (b) mapRef.current?.fitBounds(b, { padding: { top: 70, bottom: 190, left: 60, right: 60 }, duration: reduce ? 0 : 900 });
  }, [loaded, result?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!TOKEN) {
    return (
      <div className="map-missing" role="alert">
        <strong>The map needs a Mapbox token.</strong>
        <p>Add <code>VITE_MAPBOX_TOKEN</code> to your <code>.env</code> file and restart the dev server.</p>
      </div>
    );
  }
  if (isSecretMapboxToken(TOKEN)) {
    // Secret tokens (sk.) must never reach a browser: refuse to use one, even by mistake.
    return (
      <div className="map-missing" role="alert">
        <strong>VITE_MAPBOX_TOKEN is a secret token.</strong>
        <p>Browsers may only use a <em>public</em> token (it starts with <code>pk.</code>). Keep secret tokens on the server.</p>
      </div>
    );
  }

  const onClick = (e: MapMouseEvent) => {
    const feats = e.features ?? [];
    const cp = feats.find((f) => f.layer?.id === "cp-selected" || f.layer?.id === "cp-other");
    if (cp?.properties) {
      onSelect(String(cp.properties.routeId));
      setPopup({ routeId: String(cp.properties.routeId), idx: Number(cp.properties.idx) });
      return;
    }
    const hit = feats.find((f) => f.layer?.id === "routes-hit");
    if (hit?.properties) onSelect(String(hit.properties.id));
    else setPopup(null);
  };

  const popupCp = popup ? routes?.find((r) => r.id === popup.routeId)?.checkpoints[popup.idx] : undefined;
  const first = routes?.[0]?.geometry.coordinates;
  const sel = selectedId ?? "";

  return (
    <Map
      ref={mapRef}
      mapboxAccessToken={TOKEN}
      initialViewState={{ longitude: -98, latitude: 39, zoom: 3.5 }}
      mapStyle="mapbox://styles/mapbox/light-v11"
      interactiveLayerIds={INTERACTIVE}
      cursor={cursor}
      onLoad={() => setLoaded(true)}
      onClick={onClick}
      onMouseEnter={() => setCursor("pointer")}
      onMouseLeave={() => setCursor("")}
      onError={(e) => setMapError(e.error?.message ?? "The map failed to load.")}
    >
      <NavigationControl position="top-right" showCompass={false} />
      {mapError && <div className="chip-status chip-status-error" role="alert">{mapError}</div>}

      {routesFC && segmentsFC && checkpointsFC && (
        <>
          <HeatmapLayer query={heatmap} />

          <Source id="routes" type="geojson" data={routesFC}>
            <Layer id="routes-muted" type="line" filter={ex(["!=", ["get", "id"], sel])}
                   layout={{ "line-cap": "round", "line-join": "round" }}
                   paint={{ "line-color": routeColorExpr, "line-width": 4, "line-opacity": 0.7 }} />
            <Layer id="routes-hit" type="line" filter={ex(["!=", ["get", "id"], sel])}
                   paint={{ "line-width": 18, "line-opacity": 0.01 }} />
          </Source>

          <Source id="selected" type="geojson" data={segmentsFC}>
            <Layer id="selected-casing" type="line" layout={{ "line-cap": "round", "line-join": "round" }}
                   paint={{ "line-color": routeColor(sel), "line-width": 11 }} />
            <Layer id="selected-risk" type="line" layout={{ "line-cap": "round", "line-join": "round" }}
                   paint={{ "line-color": levelColorExpr, "line-width": 5 }} />
          </Source>

          <Source id="checkpoints" type="geojson" data={checkpointsFC}>
            <Layer id="cp-other" type="circle" filter={ex(["!=", ["get", "routeId"], sel])}
                   paint={{ "circle-radius": 3.5, "circle-color": levelColorExpr, "circle-opacity": 0.6,
                            "circle-stroke-width": 1, "circle-stroke-color": "#ffffff" }} />
            <Layer id="cp-selected" type="circle" filter={ex(["==", ["get", "routeId"], sel])}
                   paint={{ "circle-radius": ex(["interpolate", ["linear"], ["zoom"], 4, 4.5, 10, 8]),
                            "circle-color": levelColorExpr, "circle-stroke-width": 2, "circle-stroke-color": "#ffffff" }} />
          </Source>

          {first && (
            <>
              <Marker longitude={first[0][0]} latitude={first[0][1]} anchor="center">
                <div className="pin pin-start" title="Start" />
              </Marker>
              <Marker longitude={first[first.length - 1][0]} latitude={first[first.length - 1][1]} anchor="center">
                <div className="pin pin-end" title="End" />
              </Marker>
            </>
          )}

          {popup && popupCp && (
            <Popup longitude={popupCp.lon} latitude={popupCp.lat} anchor="bottom" offset={12}
                   closeOnClick={false} onClose={() => setPopup(null)} maxWidth="300px">
              <CheckpointPopup cp={popupCp} routeId={popup.routeId} />
            </Popup>
          )}

          <Legend routeIds={routes?.map((r) => r.id) ?? []} />
        </>
      )}
    </Map>
  );
}
