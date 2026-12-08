import { useMemo, useState } from "react";
import type { AnalyzeRequest, GeocodeResult } from "../api/types";
import { defaultDeparture } from "../lib/format";
import { LocationInput } from "./LocationInput";

const INTERVALS = [10, 25, 50] as const;
const WEIGHT_PRESETS = [20_000, 40_000, 80_000];
const MAX_WEIGHT = 150_000;
const WINDOW_DAYS = 5;

interface Props {
  loading: boolean;
  onSubmit: (req: AnalyzeRequest) => void;
}

export function TripForm({ loading, onSubmit }: Props) {
  const [origin, setOrigin] = useState<GeocodeResult | null>(null);
  const [destination, setDestination] = useState<GeocodeResult | null>(null);
  const [departure, setDeparture] = useState(defaultDeparture);
  const [weight, setWeight] = useState("40000");
  const [interval, setIntervalMi] = useState<number>(25);

  const problem = useMemo(() => {
    const w = Number(weight);
    if (!origin || !destination) return "Choose a start and an end from the suggestions.";
    if (!Number.isFinite(w) || w <= 0 || w > MAX_WEIGHT) return `Load weight must be between 1 and ${MAX_WEIGHT.toLocaleString()} lb.`;
    const t = new Date(departure).getTime();
    if (Number.isNaN(t)) return "Choose a departure time.";
    if (t < Date.now() - 3_600_000) return "Departure can't be in the past.";
    if (t > Date.now() + WINDOW_DAYS * 86_400_000) return `Departure must be within ${WINDOW_DAYS} days, the range the weather forecast covers.`;
    return null;
  }, [origin, destination, weight, departure]);

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (problem || !origin || !destination) return;
    onSubmit({
      origin: { lat: origin.lat, lon: origin.lon },
      destination: { lat: destination.lat, lon: destination.lon },
      departure_time: new Date(departure).toISOString(), // local input -> unambiguous UTC instant
      load_weight: Number(weight),
      checkpoint_interval: interval,
    });
  };

  return (
    <form className="trip-form" onSubmit={submit} noValidate>
      <LocationInput label="Start" value={origin} onChange={setOrigin} placeholder="City or address" />
      <LocationInput label="End" value={destination} onChange={setDestination} placeholder="City or address" />

      <div className="field">
        <label htmlFor="departure">Departure (your local time)</label>
        <input id="departure" type="datetime-local" value={departure} onChange={(e) => setDeparture(e.target.value)} />
      </div>

      <div className="field">
        <label htmlFor="weight">Load weight (lb)</label>
        <input id="weight" type="number" inputMode="numeric" min={1} max={MAX_WEIGHT} step={500}
               value={weight} onChange={(e) => setWeight(e.target.value)} />
        <div className="chips" role="group" aria-label="Weight presets">
          {WEIGHT_PRESETS.map((w) => (
            <button type="button" key={w} className="chip" aria-pressed={Number(weight) === w}
                    onClick={() => setWeight(String(w))}>
              {w.toLocaleString()}
            </button>
          ))}
        </div>
      </div>

      <fieldset className="field">
        <legend>Weather check every</legend>
        <div className="segmented" role="radiogroup">
          {INTERVALS.map((n) => (
            <button type="button" key={n} role="radio" aria-checked={interval === n}
                    className={interval === n ? "is-on" : undefined} onClick={() => setIntervalMi(n)}>
              {n} mi
            </button>
          ))}
        </div>
      </fieldset>

      {problem && (origin || destination) && <p className="hint">{problem}</p>}
      <button className="primary" type="submit" disabled={loading || !!problem}>
        {loading ? "Analyzing routes…" : "Analyze routes"}
      </button>
    </form>
  );
}
