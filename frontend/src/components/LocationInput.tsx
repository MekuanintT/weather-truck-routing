import { useEffect, useId, useRef, useState } from "react";
import type { GeocodeResult } from "../api/types";
import { useGeocode } from "../hooks/useGeocode";

interface Props {
  label: string;
  value: GeocodeResult | null;
  onChange: (v: GeocodeResult | null) => void;
  placeholder?: string;
}

export function LocationInput({ label, value, onChange, placeholder }: Props) {
  const id = useId();
  const [text, setText] = useState(value?.label ?? "");
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const boxRef = useRef<HTMLDivElement>(null);
  const { data, isFetching, isError } = useGeocode(text, open && !value);
  const options = data ?? [];

  useEffect(() => {
    const close = (e: MouseEvent) => {
      if (!boxRef.current?.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, []);

  const pick = (r: GeocodeResult) => {
    onChange(r);
    setText(r.label);
    setOpen(false);
  };

  const onKeyDown = (e: React.KeyboardEvent) => {
    if (!open || options.length === 0) return;
    if (e.key === "ArrowDown") { e.preventDefault(); setActive((a) => (a + 1) % options.length); }
    else if (e.key === "ArrowUp") { e.preventDefault(); setActive((a) => (a - 1 + options.length) % options.length); }
    else if (e.key === "Enter") { e.preventDefault(); pick(options[active]); }
    else if (e.key === "Escape") setOpen(false);
  };

  return (
    <div className="field" ref={boxRef}>
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type="text"
        role="combobox"
        aria-expanded={open}
        aria-controls={`${id}-list`}
        autoComplete="off"
        placeholder={placeholder}
        value={text}
        className={value ? "is-picked" : undefined}
        onChange={(e) => {
          setText(e.target.value);
          setActive(0);
          setOpen(true);
          if (value) onChange(null); // editing the text invalidates the chosen place
        }}
        onFocus={() => setOpen(true)}
        onKeyDown={onKeyDown}
      />
      {open && !value && text.trim().length >= 3 && (
        <ul id={`${id}-list`} role="listbox" className="suggestions">
          {isFetching && options.length === 0 && <li className="suggestion-note">Searching…</li>}
          {isError && <li className="suggestion-note">Search failed. Keep typing to retry.</li>}
          {!isFetching && !isError && options.length === 0 && <li className="suggestion-note">No places found</li>}
          {options.map((o, i) => (
            <li
              key={`${o.lat},${o.lon}`}
              role="option"
              aria-selected={i === active}
              className={i === active ? "is-active" : undefined}
              onMouseEnter={() => setActive(i)}
              onMouseDown={(e) => { e.preventDefault(); pick(o); }}
            >
              {o.label}
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}
