import { useState } from "react";
import { api, qs } from "../api";
import { useApi, waitForJob } from "../hooks";
import { CandidateLabel } from "./Identification";

type Candidate = Parameters<typeof CandidateLabel>[0]["c"];

type Base = {
  id: number;
  target: string;
  author: "ai" | "auto";
  status: "pending" | "accepted" | "rejected";
  created_at: string;
};

type IdentPayload = {
  group_ids: number[];
  label: string;
  media_type: "series" | "movie";
  year: number | null;
  ordering?: string | null;
  candidates: Candidate[];
  reason?: string;
};

type MappingPayload = {
  file_id: number;
  group_id: number;
  relpath: string;
  season: number;
  episode: number;
  episode_end: number | null;
  reason?: string;
};

type GroupEditPayload = {
  group_id: number;
  changes: {
    label?: string;
    variant_label?: string;
    status?: string;
    merge_into?: number;
    split_files?: number[];
  };
  reason?: string;
};

type Proposal = Base &
  (
    | { kind: "identification"; payload: IdentPayload }
    | { kind: "mapping"; payload: MappingPayload }
    | { kind: "group_edit"; payload: GroupEditPayload }
  );

const KIND_LABEL: Record<Proposal["kind"], string> = {
  identification: "Identificación",
  mapping: "Episodio",
  group_edit: "Cambio de grupo",
};

function episodeCode(p: MappingPayload): string {
  const pad = (n: number) => String(n).padStart(2, "0");
  const end = p.episode_end != null && p.episode_end !== p.episode ? `-E${pad(p.episode_end)}` : "";
  return `S${pad(p.season)}E${pad(p.episode)}${end}`;
}

function GroupChanges({ c }: { c: GroupEditPayload["changes"] }) {
  return (
    <ul>
      {c.label != null && <li>Nombre: «{c.label}»</li>}
      {c.variant_label != null && <li>Variante: «{c.variant_label}»</li>}
      {c.status != null && <li>Estado: {c.status}</li>}
      {c.merge_into != null && (
        <li>
          Unir con el grupo <a href={`#/series/${c.merge_into}`}>{c.merge_into}</a>
        </li>
      )}
      {c.split_files && <li>Separar {c.split_files.length} fichero(s) en un grupo nuevo</li>}
    </ul>
  );
}

export function ProposalsPage() {
  const [status, setStatus] = useState("pending");
  const [kind, setKind] = useState("");
  const list = useApi<{ items: Proposal[] }>(
    `/api/proposals${qs({ status, kind: kind || undefined, limit: 200 })}`,
    [status, kind],
  );
  const [msg, setMsg] = useState<string | null>(null);

  const reject = async (p: Proposal) => {
    setMsg("Guardando…");
    try {
      await api.post(`/api/proposals/${p.id}/reject`);
      setMsg("Rechazada");
      list.reload();
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  const accept = async (p: Proposal, choice = 0) => {
    setMsg("Guardando…");
    try {
      const r = await api.post<{ job_id?: number }>(`/api/proposals/${p.id}/accept`, { choice });
      list.reload();
      if (r.job_id == null) {
        setMsg("Aceptada");
        return;
      }
      setMsg("Aceptada; descargando episodios…");
      const job = await waitForJob(r.job_id);
      setMsg(job.status === "done" ? `Aceptada: ${job.message ?? ""}` : (job.error ?? job.status));
      list.reload();
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  const pending = (p: Proposal) => p.status === "pending";

  return (
    <section>
      <h1>Propuestas</h1>
      <p className="muted">
        Identificaciones dudosas y propuestas de la IA (por MCP). Nada cambia hasta que lo aceptas
        tú, y entonces el cambio queda a tu nombre.
      </p>
      <div className="row">
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Estado">
          <option value="pending">Pendientes</option>
          <option value="accepted">Aceptadas</option>
          <option value="rejected">Rechazadas</option>
        </select>
        <select value={kind} onChange={(e) => setKind(e.target.value)} aria-label="Tipo">
          <option value="">Todos los tipos</option>
          {Object.entries(KIND_LABEL).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        {msg && <span>{msg}</span>}
      </div>
      {list.error && <p className="error">{list.error}</p>}
      {list.data?.items.length === 0 && <p className="muted">No hay propuestas.</p>}
      {list.data?.items.map((p) => (
        <div key={p.id} className="box">
          <p className="muted">
            {KIND_LABEL[p.kind] ?? p.kind} · {p.author === "ai" ? "IA" : "regla"} ·{" "}
            {p.created_at.slice(0, 16).replace("T", " ")}
          </p>

          {p.kind === "identification" && (
            <>
              <h2>
                <a href={`#/series/${p.payload.group_ids[0]}`}>{p.payload.label}</a>
                {p.payload.year ? ` (${p.payload.year})` : ""}{" "}
                <span className="muted">· {p.payload.group_ids.length} variante(s)</span>
              </h2>
              {p.payload.candidates.length === 0 ? (
                <p className="muted">Sin candidatos: búscala a mano en el detalle de la serie.</p>
              ) : (
                <ol>
                  {p.payload.candidates.map((c, i) => (
                    <li key={`${c.provider}-${c.provider_id}`}>
                      <CandidateLabel c={{ ...c, title: c.title || `${c.provider} ${c.provider_id}` }} />
                      {p.payload.ordering ? <span className="muted"> · orden {p.payload.ordering}</span> : null}{" "}
                      {pending(p) && (
                        <button type="button" onClick={() => void accept(p, i)}>
                          Aceptar
                        </button>
                      )}
                    </li>
                  ))}
                </ol>
              )}
            </>
          )}

          {p.kind === "mapping" && (
            <>
              <h2>
                <a href={`#/series/${p.payload.group_id}`}>{p.payload.relpath}</a>
              </h2>
              <p>
                Asignar a <strong>{episodeCode(p.payload)}</strong>
              </p>
            </>
          )}

          {p.kind === "group_edit" && (
            <>
              <h2>
                <a href={`#/series/${p.payload.group_id}`}>Grupo {p.payload.group_id}</a>
              </h2>
              <GroupChanges c={p.payload.changes} />
            </>
          )}

          {p.payload.reason && <p className="muted">Motivo: {p.payload.reason}</p>}

          {pending(p) && (
            <div className="row">
              {p.kind !== "identification" && (
                <button type="button" onClick={() => void accept(p)}>
                  Aceptar
                </button>
              )}
              <button type="button" onClick={() => void reject(p)}>
                {p.kind === "identification" ? "Rechazar todas" : "Rechazar"}
              </button>
            </div>
          )}
        </div>
      ))}
    </section>
  );
}
