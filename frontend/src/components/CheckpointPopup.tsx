import type { Checkpoint } from "../api/types";
import { formatDayTime, fmtNumber } from "../lib/format";
import { effectiveLevel, levelByName, levelColor, levelLabel } from "../lib/risk";

export function CheckpointPopup({ cp, routeId }: { cp: Checkpoint; routeId: string }) {
  const level = effectiveLevel(cp);
  return (
    <div className="popup">
      <div className="popup-head">
        <span className="swatch" style={{ background: levelColor(level) }} />
        <strong>{cp.forecast_available ? `${levelLabel(level)} risk` : "No forecast yet"}</strong>
      </div>
      <p className="popup-sub">Route {routeId}, mile {Math.round(cp.mile)}. Arrive {formatDayTime(cp.eta)}.</p>
      {cp.forecast_available ? (
        <dl className="popup-grid">
          <dt>Wind</dt><dd>{fmtNumber(cp.wind_mph, 0, "mph")}{cp.components.wind && ` (${levelByName(cp.components.wind).label.toLowerCase()})`}</dd>
          <dt>Rain</dt><dd>{fmtNumber(cp.rain_in_hr, 2, "in/hr")}{cp.components.rain && ` (${levelByName(cp.components.rain).label.toLowerCase()})`}</dd>
          <dt>Snow</dt><dd>{fmtNumber(cp.snow_in_hr, 1, "in/hr")}{cp.components.snow && ` (${levelByName(cp.components.snow).label.toLowerCase()})`}</dd>
        </dl>
      ) : (
        <p className="popup-sub">No forecast covers your arrival time here, so this stop isn't scored. It is not assumed to be safe.</p>
      )}
      {cp.escalated_by_load && (
        <p className="popup-load">Raised to {levelLabel(cp.level).toLowerCase()} because of your load weight in this wind.</p>
      )}
    </div>
  );
}
