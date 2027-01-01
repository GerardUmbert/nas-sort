import { useState } from "react";
import { api, qs } from "../api";
import { useApi, waitForJob } from "../hooks";
import { CandidateLabel } from "./Identification";

type Proposal = {
  id: number;
  kind: string;
  target: string;
  author: "ai" | "auto";
  status: "pending" | "accepted" | "rejected";
  created_at: string;
  payload: {
    group_ids: number[];
    label: string;
    media_type: "series" | "movie";
    year: number | null;
    candidates: Parameters<typeof CandidateLabel>[0]["c"][];
  };
};

export function ProposalsPage() {
  const [status, setStatus] = useState("pending");
  const list = useApi<{ items: Proposal[] }>(`/api/proposals${qs({ status, limit: 200 })}`, [status]);
  const [msg, setMsg] = useState<string | null>(null);

  const decide = async (p: Proposal, choice: number | null) => {
    setMsg("Guardando…");
    try {
      if (choice === null) {
        await api.post(`/api/proposals/${p.id}/reject`);
        setMsg("Rechazada");
      } else {
        const r = await api.post<{ job_id: number }>(`/api/proposals/${p.id}/accept`, { choice });
        list.reload();
        setMsg("Aceptada; descargando episodios…");
        const job = await waitForJob(r.job_id);
        setMsg(job.status === "done" ? `Aceptada: ${job.message ?? ""}` : (job.error ?? job.status));
      }
      list.reload();
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  return (
    <section>
      <h1>Propuestas</h1>
      <p className="muted">
        Identificaciones que no superan el umbral de confianza. Nada entra en un plan hasta que lo
        decides tú.
      </p>
      <div className="row">
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Estado">
          <option value="pending">Pendientes</option>
          <option value="accepted">Aceptadas</option>
          <option value="rejected">Rechazadas</option>
        </select>
        {msg && <span>{msg}</span>}
      </div>
      {list.error && <p className="error">{list.error}</p>}
      {list.data?.items.length === 0 && <p className="muted">No hay propuestas.</p>}
      {list.data?.items.map((p) => (
        <div key={p.id} className="box">
          <h2>
            <a href={`#/series/${p.payload.group_ids[0]}`}>{p.payload.label}</a>
            {p.payload.year ? ` (${p.payload.year})` : ""}{" "}
            <span className="muted">
              · {p.payload.group_ids.length} variante(s) · {p.author === "ai" ? "IA" : "regla"}
            </span>
          </h2>
          {p.payload.candidates.length === 0 ? (
            <p className="muted">
              Sin candidatos: búscala a mano en el detalle de la serie.
            </p>
          ) : (
            <ol>
              {p.payload.candidates.map((c, i) => (
                <li key={`${c.provider}-${c.provider_id}`}>
                  <CandidateLabel c={c} />{" "}
                  {p.status === "pending" && (
                    <button type="button" onClick={() => void decide(p, i)}>
                      Aceptar
                    </button>
                  )}
                </li>
              ))}
            </ol>
          )}
          {p.status === "pending" && (
            <button type="button" onClick={() => void decide(p, null)}>
              Rechazar todas
            </button>
          )}
        </div>
      ))}
    </section>
  );
}
