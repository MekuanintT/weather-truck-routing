import { LEVELS, UNKNOWN_COLOR, routeColor } from "../lib/risk";

export function Legend({ routeIds }: { routeIds: string[] }) {
  return (
    <div className="legend">
      <ul aria-label="Risk colours">
        {LEVELS.map((l) => (
          <li key={l.key}><i style={{ background: l.color }} />{l.label}</li>
        ))}
        <li><i style={{ background: UNKNOWN_COLOR }} />No forecast</li>
      </ul>
      <ul aria-label="Route colours" className="legend-routes">
        {routeIds.map((id) => (
          <li key={id}><i className="legend-line" style={{ background: routeColor(id) }} />Route {id}</li>
        ))}
      </ul>
    </div>
  );
}
