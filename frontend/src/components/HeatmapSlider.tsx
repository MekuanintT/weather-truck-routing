import { LEVELS, UNKNOWN_COLOR, levelLabel } from "../lib/risk";

const dayHour = new Intl.DateTimeFormat(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });

interface Props {
  times: string[];
  worst: number[]; // worst risk level on the corridor for each hour, -1 when no forecast
  hour: number;
  onHour: (h: number) => void;
  playing: boolean;
  onTogglePlay: () => void;
  visible: boolean;
  onToggleVisible: (v: boolean) => void;
}

/**
 * The ribbon under the slider colours every hour by the worst risk anywhere on the
 * corridor, so you can see when the weather turns before you drag to it.
 */
export function HeatmapSlider({ times, worst, hour, onHour, playing, onTogglePlay, visible, onToggleVisible }: Props) {
  const last = times.length - 1;
  const w = worst[hour] ?? -1;
  return (
    <div className="timeline">
      <div className="timeline-top">
        <button type="button" className="play" onClick={onTogglePlay} aria-label={playing ? "Pause forecast" : "Play forecast"}>
          {playing ? "Pause" : "Play"}
        </button>
        <div className="timeline-when">
          <span className="timeline-time">{dayHour.format(new Date(times[hour]))}</span>
          <span className="timeline-offset">{hour === 0 ? "Departure" : `${hour} h after departure`}</span>
        </div>
        <span className="timeline-worst">
          <i style={{ background: w < 0 ? UNKNOWN_COLOR : LEVELS[w].color }} />
          {w < 0 ? "No forecast" : `Worst on route: ${levelLabel(w).toLowerCase()}`}
        </span>
        <label className="toggle">
          <input type="checkbox" checked={visible} onChange={(e) => onToggleVisible(e.target.checked)} />
          Show heatmap
        </label>
      </div>

      <div className="scrubwrap">
        <div className="ribbon" aria-hidden="true" style={{ gridTemplateColumns: `repeat(${times.length}, 1fr)` }}>
          {worst.map((lvl, i) => (
            <span key={i} style={{ background: lvl < 0 ? UNKNOWN_COLOR : LEVELS[lvl].color }} />
          ))}
        </div>
        <input
          className="scrub"
          type="range"
          min={0}
          max={last}
          step={1}
          value={hour}
          onChange={(e) => onHour(Number(e.target.value))}
          aria-label="Forecast hour"
          aria-valuetext={`${dayHour.format(new Date(times[hour]))}, worst risk ${w < 0 ? "unknown" : levelLabel(w)}`}
        />
      </div>
      <div className="scale" aria-hidden="true">
        {[0, 12, 24, 36, 48].map((h) => (
          <span key={h}>{h === 0 ? "Departure" : `+${h} h`}</span>
        ))}
      </div>
    </div>
  );
}
