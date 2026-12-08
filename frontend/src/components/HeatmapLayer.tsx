import type { UseQueryResult } from "@tanstack/react-query";
import type { FeatureCollection, Point } from "geojson";
import type { ExpressionSpecification } from "mapbox-gl";
import { useEffect, useMemo, useRef, useState } from "react";
import { Layer, Source } from "react-map-gl/mapbox";
import type { HeatmapResponse } from "../api/types";
import { HeatmapSlider } from "./HeatmapSlider";

/** Low risk still gets a faint green so the corridor is visible; severe sits near the red stop. */
const weightOf = (score: number | null) => (score === null ? 0 : 0.12 + 0.88 * (score / 4));

function toFeatures(data: HeatmapResponse, hour: number): FeatureCollection<Point, { w: number }> {
  return {
    type: "FeatureCollection",
    features: data.points.map((p) => ({
      type: "Feature",
      properties: { w: weightOf(p.scores[hour]) },
      geometry: { type: "Point", coordinates: [p.lon, p.lat] },
    })),
  };
}

const ex = (e: unknown) => e as ExpressionSpecification;
const EMPTY: FeatureCollection<Point, { w: number }> = { type: "FeatureCollection", features: [] };

/**
 * Holds the slider state itself, so dragging re-renders only this component and its
 * GeoJSON source, never the map or the route layers. Data is fetched once per analysis;
 * each tick just swaps the `w` weight property.
 */
export function HeatmapLayer({ query }: { query: UseQueryResult<HeatmapResponse> }) {
  const data = query.data;
  const [hour, setHour] = useState(0);
  const [mapHour, setMapHour] = useState(0); // trails `hour` by at most one frame
  const [playing, setPlaying] = useState(false);
  const [visible, setVisible] = useState(true);
  const raf = useRef(0);

  // Reset when a new analysis arrives.
  useEffect(() => { setHour(0); setMapHour(0); setPlaying(false); }, [data]);

  // Throttle map updates to one per animation frame.
  useEffect(() => {
    cancelAnimationFrame(raf.current);
    raf.current = requestAnimationFrame(() => setMapHour(hour));
    return () => cancelAnimationFrame(raf.current);
  }, [hour]);

  useEffect(() => {
    if (!playing || !data) return;
    const id = setInterval(() => setHour((h) => (h >= data.hours.length - 1 ? 0 : h + 1)), 600);
    return () => clearInterval(id);
  }, [playing, data]);

  const worst = useMemo(
    () => (data ? data.hours.map((h) => data.points.reduce((m, p) => Math.max(m, p.scores[h] ?? -1), -1)) : []),
    [data],
  );
  const features = useMemo(() => (data ? toFeatures(data, mapHour) : null), [data, mapHour]);

  // The source is always mounted (empty until data arrives) and this component is rendered
  // before the route layers, so the heatmap always sits underneath the routes.
  return (
    <>
      <Source id="heat" type="geojson" data={features ?? EMPTY}>
        <Layer
          id="heat-layer"
          type="heatmap"
          layout={{ visibility: visible ? "visible" : "none" }}
          paint={{
            "heatmap-weight": ex(["get", "w"]),
            "heatmap-intensity": ex(["interpolate", ["linear"], ["zoom"], 3, 0.7, 9, 1.3]),
            "heatmap-radius": ex(["interpolate", ["linear"], ["zoom"], 3, 24, 6, 48, 9, 90]),
            "heatmap-opacity": 0.7,
            "heatmap-color": ex([
              "interpolate", ["linear"], ["heatmap-density"],
              0, "rgba(60,154,95,0)",
              0.1, "rgba(60,154,95,0.5)",
              0.3, "#e0b53a",
              0.5, "#ee8a2e",
              0.72, "#d03f30",
              1, "#7a1020",
            ]),
          }}
        />
      </Source>
      {query.isPending && query.fetchStatus !== "idle" && <div className="chip-status">Loading forecast…</div>}
      {query.isError && (
        <div className="chip-status chip-status-error" role="alert">
          Weather heatmap unavailable.{" "}
          <button type="button" className="linklike" onClick={() => query.refetch()}>Try again</button>
        </div>
      )}
      {data && (
      <HeatmapSlider
        times={data.times}
        worst={worst}
        hour={hour}
        onHour={(h) => { setPlaying(false); setHour(h); }}
        playing={playing}
        onTogglePlay={() => setPlaying((p) => !p)}
        visible={visible}
        onToggleVisible={setVisible}
      />
      )}
    </>
  );
}
