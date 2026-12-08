import type { AnalyzeResponse, Route } from "../api/types";
import { formatDayTime, formatDuration, formatMiles } from "../lib/format";
import { SAFETY, levelColor, routeColor } from "../lib/risk";
import { barSegments } from "../lib/summary";

interface Props {
  data: AnalyzeResponse;
  selectedId: string | null;
  onSelect: (id: string) => void;
}

function RiskBar({ route }: { route: Route }) {
  const segs = barSegments(route.summary);
  const summary = segs.filter((x) => x.miles >= 0.5).map((x) => `${Math.round(x.miles)} miles ${x.label}`).join(", ");
  return (
    <div role="img" aria-label={`Route by distance: ${summary || "no data"}`}>
      <div className="riskbar">
        {segs.map((x) => <span key={x.key} style={{ width: `${x.pct}%`, background: x.color }} />)}
      </div>
      <ul className="riskkey">
        {segs.filter((x) => x.miles >= 0.5).map((x) => (
          <li key={x.key}><i style={{ background: x.color }} />{Math.round(x.miles)} mi {x.label}</li>
        ))}
      </ul>
    </div>
  );
}

export function RouteCards({ data, selectedId, onSelect }: Props) {
  const byId = new Map(data.routes.map((r) => [r.id, r]));
  const ordered = data.ranked_route_ids.map((id) => byId.get(id)!).filter(Boolean);

  return (
    <section aria-label="Route options">
      {data.delay_or_avoid ? (
        <div className="notice notice-danger" role="alert">
          <strong>No safe route right now.</strong> {data.explanation}
        </div>
      ) : (
        <p className="explanation">{data.explanation}</p>
      )}
      <div role="radiogroup" aria-label="Choose a route to show" className="routes">
        {ordered.map((r) => {
          const recommended = r.id === data.recommended_route_id;
          const selected = r.id === selectedId;
          return (
            <button key={r.id} type="button" role="radio" aria-checked={selected}
                    className={`route${selected ? " is-selected" : ""}`} onClick={() => onSelect(r.id)}>
              <div className="route-head">
                <i className="route-swatch" style={{ background: routeColor(r.id) }} aria-hidden="true" />
                <span className="route-name">Route {r.id}</span>
                {recommended && (
                  <span className={`badge${data.delay_or_avoid ? " badge-warn" : ""}`}>
                    {data.delay_or_avoid ? "Least risky" : "Recommended"}
                  </span>
                )}
                <span className="status" title="Worst conditions on this route">
                  <i style={{ background: levelColor(SAFETY[r.summary.safety_status].level) }} />
                  {SAFETY[r.summary.safety_status].label}
                </span>
              </div>
              {r.label && r.label !== `Route ${r.id}` && <div className="route-via">{r.label}</div>}
              <dl className="stats">
                <div><dt>Distance</dt><dd>{formatMiles(r.summary.distance_mi)}</dd></div>
                <div><dt>Drive time</dt><dd>{formatDuration(r.summary.duration_s)}</dd></div>
                <div><dt>Arrives</dt><dd>{formatDayTime(r.summary.eta)}</dd></div>
                <div><dt>Average risk</dt><dd>{r.summary.avg_risk.toFixed(2)} of 4</dd></div>
                <div><dt>Severe miles</dt><dd>{Math.round(r.summary.severe_miles).toLocaleString()} mi</dd></div>
                <div><dt>High-risk miles</dt><dd>{Math.round(r.summary.high_miles).toLocaleString()} mi</dd></div>
              </dl>
              <RiskBar route={r} />
              {!r.summary.forecast_complete && (
                <p className="route-flag">
                  {Math.round(r.summary.unknown_miles)} mi have no forecast. They are shown in grey and are not assumed to be safe.
                </p>
              )}
            </button>
          );
        })}
      </div>
      {data.warnings.map((w) => (
        <div className="notice notice-warn" key={w}>{w}</div>
      ))}
      <p className="fine">
        Drive times include a {Math.round((data.settings.truck_duration_factor - 1) * 100)}% truck adjustment.
        Arrival times are in your local time.
      </p>
    </section>
  );
}
