import { useEffect, useRef } from "react";
import { useRules } from "../hooks/useRules";
import { LEVELS } from "../lib/risk";

interface Props {
  open: boolean;
  onClose: () => void;
}

export function RiskRulesDialog({ open, onClose }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const { data, isPending, isError, refetch } = useRules(open);

  useEffect(() => {
    const d = ref.current;
    if (!d) return;
    if (open && !d.open) d.showModal();
    if (!open && d.open) d.close();
  }, [open]);

  return (
    <dialog ref={ref} className="rules" onClose={onClose}
            onClick={(e) => { if (e.target === ref.current) onClose(); }}>
      <div className="rules-body">
        <div className="rules-head">
          <h2>How risk is scored</h2>
          <button type="button" className="chip" onClick={onClose}>Close</button>
        </div>
        {isPending && <p>Loading the rules…</p>}
        {isError && (
          <p role="alert">Couldn't load the rules. <button type="button" className="linklike" onClick={() => refetch()}>Try again</button></p>
        )}
        {data && (
          <>
            <p>{data.combination}</p>
            <div className="table-scroll">
              <table>
                <thead>
                  <tr>
                    <th scope="col">Condition</th>
                    {LEVELS.map((l) => (
                      <th scope="col" key={l.key}><i style={{ background: l.color }} />{l.label}</th>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {data.conditions.map((c) => (
                    <tr key={c.key}>
                      <th scope="row">{c.label} <span className="unit">({c.unit})</span></th>
                      {c.bands.map((b, i) => <td key={i}>{b}</td>)}
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
            <p className="fine">{data.edge_note}</p>
            <h3>Load rules</h3>
            <ul>{data.load_rules.map((r) => <li key={r}>{r}</li>)}</ul>
            <h3>Choosing a route</h3>
            <ol>{data.ranking.map((r) => <li key={r}>{r}</li>)}</ol>
          </>
        )}
      </div>
    </dialog>
  );
}
