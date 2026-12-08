import { useEffect, useRef, useState } from "react";
import type { AnalyzeRequest } from "./api/types";
import { Navbar } from "./components/Navbar";
import { RiskRulesDialog } from "./components/RiskRulesDialog";
import { RouteCards } from "./components/RouteCards";
import { RouteMap } from "./components/RouteMap";
import { TripForm } from "./components/TripForm";
import { useAnalyze } from "./hooks/useAnalyze";
import { useHeatmap } from "./hooks/useHeatmap";
import type { AnalysisResult } from "./hooks/useHeatmap";

function Skeleton() {
  return (
    <div className="skeletons" aria-busy="true" aria-label="Checking routes">
      {[0, 1, 2].map((i) => <div className="skeleton" key={i} />)}
      <p className="fine">Fetching three routes and the forecast at every checkpoint. This can take up to 20 seconds on long trips.</p>
    </div>
  );
}

export default function App() {
  const analyze = useAnalyze();
  const [result, setResult] = useState<AnalysisResult | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [rulesOpen, setRulesOpen] = useState(false);
  const counter = useRef(0);
  const resultsRef = useRef<HTMLDivElement>(null);
  const heatmap = useHeatmap(result);

  // The form fills the first screen, so bring the results (the point of the page) into view.
  useEffect(() => {
    if (!result) return;
    const reduce = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
    resultsRef.current?.scrollIntoView({ behavior: reduce ? "auto" : "smooth", block: "start" });
  }, [result?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  const run = (request: AnalyzeRequest) => {
    setResult(null);
    setSelectedId(null);
    analyze.mutate(request, {
      onSuccess: (data) => {
        setResult({ id: ++counter.current, request, data });
        setSelectedId(data.recommended_route_id ?? data.routes[0]?.id ?? null);
      },
    });
  };

  return (
    <div className="app">
      <Navbar onOpenRules={() => setRulesOpen(true)} />
      <div className="layout">
        <aside className="sidebar">
          <header>
            <h2>Plan a trip</h2>
            <p className="lede">Compare routes by the weather you'll actually meet, at the time you'll be there, for your load.</p>
          </header>

          <TripForm loading={analyze.isPending} onSubmit={run} />

          <div className="results" ref={resultsRef}>
            {analyze.isPending && <Skeleton />}
            {analyze.isError && (
              <div className="notice notice-danger" role="alert">
                <strong>Couldn't check this trip.</strong> {analyze.error.message}
              </div>
            )}
            {result && <RouteCards data={result.data} selectedId={selectedId} onSelect={setSelectedId} />}
            {result && (
              <button type="button" className="show-map"
                      onClick={() => document.getElementById("map")?.scrollIntoView({ behavior: "smooth" })}>
                Show map and weather heatmap
              </button>
            )}
            {!result && !analyze.isPending && !analyze.isError && (
              <p className="empty">Choose where you're going and when you leave. You'll get up to three routes, each checked for wind, rain and snow along the way.</p>
            )}
          </div>
        </aside>

        <main className="mapwrap" id="map">
          <RouteMap result={result} selectedId={selectedId} onSelect={setSelectedId} heatmap={heatmap} />
        </main>
      </div>
      <RiskRulesDialog open={rulesOpen} onClose={() => setRulesOpen(false)} />
    </div>
  );
}
