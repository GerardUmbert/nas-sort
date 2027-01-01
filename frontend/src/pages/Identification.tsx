import { useState } from "react";
import { api, qs } from "../api";
import { useApi, waitForJob } from "../hooks";
import type { Identification } from "./Series";

type Candidate = {
  provider: "tmdb" | "tvdb";
  provider_id: string;
  media_type: "series" | "movie";
  title: string;
  original_title: string | null;
  year: number | null;
  episode_count: number | null;
  hinted: boolean;
  score?: number;
};

type Ordering = { ordering: string; name: string; type: string; episode_count?: number };

const SOURCE_LABEL: Record<string, string> = {
  auto: "automática",
  jellyfin: "con pista de Jellyfin",
  manual: "manual",
};

export function providerUrl(provider: string, id: string, mediaType: string): string {
  if (provider === "tmdb") return `https://www.themoviedb.org/${mediaType === "movie" ? "movie" : "tv"}/${id}`;
  return `https://thetvdb.com/dereferrer/${mediaType === "movie" ? "movie" : "series"}/${id}`;
}

export function CandidateLabel({ c }: { c: Candidate }) {
  return (
    <>
      <a href={providerUrl(c.provider, c.provider_id, c.media_type)} target="_blank" rel="noreferrer">
        {c.title}
      </a>
      {c.year ? ` (${c.year})` : ""}
      {c.original_title && c.original_title !== c.title && <span className="muted"> · {c.original_title}</span>}
      <span className="muted">
        {" "}
        · {c.provider.toUpperCase()} {c.provider_id}
        {c.episode_count ? ` · ${c.episode_count} episodios` : ""}
        {c.score != null ? ` · ${c.score} %` : ""}
        {c.hinted ? " · Jellyfin" : ""}
      </span>
    </>
  );
}

export function IdentificationPanel({
  groupId,
  label,
  mediaType,
  ident,
  onChange,
}: {
  groupId: number;
  label: string;
  mediaType: "series" | "movie";
  ident: Identification | null;
  onChange: () => void;
}) {
  const [q, setQ] = useState(label);
  const [provider, setProvider] = useState<"tmdb" | "tvdb">(ident?.provider === "tvdb" ? "tvdb" : "tmdb");
  const [results, setResults] = useState<Candidate[] | null>(null);
  const [chosen, setChosen] = useState<Candidate | null>(null);
  const [orderings, setOrderings] = useState<Ordering[] | null>(null);
  const [ordering, setOrdering] = useState("aired");
  const [msg, setMsg] = useState<string | null>(null);

  const run = async (what: string, fn: () => Promise<number | null | void>) => {
    setMsg(what);
    try {
      const jobId = await fn();
      if (typeof jobId === "number") {
        const job = await waitForJob(jobId);
        setMsg(job.status === "done" ? (job.message ?? "Hecho") : (job.error ?? job.status));
      } else setMsg(null);
      onChange();
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  const search = async (e: React.FormEvent) => {
    e.preventDefault();
    setChosen(null);
    setOrderings(null);
    try {
      setResults(
        await api.get<Candidate[]>(`/api/metadata/search${qs({ q, provider, media_type: mediaType })}`),
      );
      setMsg(null);
    } catch (err) {
      setMsg((err as Error).message);
    }
  };

  const choose = async (c: Candidate) => {
    setChosen(c);
    setOrdering(mediaType === "movie" ? "movie" : "aired");
    if (mediaType === "series") {
      try {
        setOrderings(await api.get<Ordering[]>(`/api/metadata/orderings${qs({ provider: c.provider, provider_id: c.provider_id })}`));
      } catch {
        setOrderings([{ ordering: "aired", name: "Emisión", type: "emisión" }]);
      }
    }
  };

  const apply = (c: { provider: string; provider_id: string }, ord: string) =>
    run("Guardando y descargando episodios…", async () => {
      const r = await api.put<{ job_id: number }>(`/api/groups/${groupId}/identification`, {
        provider: c.provider,
        provider_id: c.provider_id,
        ordering: ord,
        media_type: mediaType,
        apply_to_siblings: true,
      });
      setResults(null);
      setChosen(null);
      return r.job_id;
    });

  return (
    <div className="box">
      <h2>Identificación</h2>
      {ident ? (
        <p>
          <a href={providerUrl(ident.provider, ident.provider_id, mediaType)} target="_blank" rel="noreferrer">
            {(ident as Identification & { title?: string }).title ?? `${ident.provider.toUpperCase()} ${ident.provider_id}`}
          </a>{" "}
          <span className="muted">
            · {ident.provider.toUpperCase()} {ident.provider_id} · orden {ident.ordering} ·{" "}
            {SOURCE_LABEL[ident.source] ?? ident.source} · autor {ident.author}
            {ident.confidence != null ? ` · confianza ${Math.round(ident.confidence * 100)} %` : ""}
          </span>{" "}
          <button
            type="button"
            onClick={() => void run("Quitando…", () => api.del(`/api/groups/${groupId}/identification`))}
          >
            Quitar
          </button>
        </p>
      ) : (
        <p className="muted">Sin identificar.</p>
      )}
      <div className="row">
        <button
          type="button"
          onClick={() =>
            void run("Identificando…", async () => {
              const r = await api.post<{ job_id: number }>("/api/identify", { group_ids: [groupId], force: true });
              return r.job_id;
            })
          }
        >
          Identificar automáticamente
        </button>
        {ident && mediaType === "series" && (
          <button type="button" onClick={() => void choose({ ...(ident as unknown as Candidate), media_type: mediaType, title: "" })}>
            Cambiar orden de episodios
          </button>
        )}
      </div>
      <form className="row" onSubmit={search}>
        <select value={provider} onChange={(e) => setProvider(e.target.value as "tmdb" | "tvdb")} aria-label="Proveedor">
          <option value="tmdb">TMDB</option>
          <option value="tvdb">TheTVDB</option>
        </select>
        <input value={q} onChange={(e) => setQ(e.target.value)} aria-label="Buscar serie" />
        <button type="submit">Buscar</button>
      </form>
      {results && results.length === 0 && <p className="muted">Sin resultados.</p>}
      {results && results.length > 0 && !chosen && (
        <ul>
          {results.map((c) => (
            <li key={`${c.provider}-${c.provider_id}`}>
              <CandidateLabel c={c} />{" "}
              <button type="button" onClick={() => void (mediaType === "movie" ? apply(c, "movie") : choose(c))}>
                Elegir
              </button>
            </li>
          ))}
        </ul>
      )}
      {chosen && orderings && (
        <form
          className="row"
          onSubmit={(e) => {
            e.preventDefault();
            void apply(chosen, ordering);
          }}
        >
          <span>
            {chosen.title || `${chosen.provider.toUpperCase()} ${chosen.provider_id}`}: orden de episodios
          </span>
          <select value={ordering} onChange={(e) => setOrdering(e.target.value)} aria-label="Orden">
            {orderings.map((o) => (
              <option key={o.ordering} value={o.ordering}>
                {o.name} ({o.type}
                {o.episode_count ? `, ${o.episode_count} ep.` : ""})
              </option>
            ))}
          </select>
          <button type="submit">Aplicar a esta serie y sus variantes</button>
          <button type="button" onClick={() => setChosen(null)}>
            Cancelar
          </button>
        </form>
      )}
      {msg && <p>{msg}</p>}
    </div>
  );
}

type MatrixCell = { state: "present" | "missing" | "duplicate" | "conflict" | "low"; files: number[] };
type Matrix = {
  series: { title: string; year: number | null } | null;
  columns: { id: number; label: string; variant_label: string }[];
  rows: { season: number; episode: number; absolute: number | null; title: string | null; cells: Record<string, MatrixCell> }[];
  summary: Record<string, Record<MatrixCell["state"], number>>;
  orphans: Record<string, number[]>;
  unmapped: { group_id: number; id: number; relpath: string }[];
  mappings: Record<string, { method: string; confidence: number | null; author: string }>;
};

const STATE_LABEL: Record<MatrixCell["state"], string> = {
  present: "✓",
  missing: "falta",
  duplicate: "duplicado",
  conflict: "conflicto",
  low: "dudoso",
};

export function MatrixView({ groupId, files }: { groupId: number; files: { id: number; relpath: string }[] }) {
  const m = useApi<Matrix>(`/api/groups/${groupId}/matrix`, [groupId]);
  const [onlyProblems, setOnlyProblems] = useState(false);
  const names = new Map(files.map((f) => [f.id, f.relpath.split("/").pop() ?? f.relpath]));

  if (m.error) return <p className="muted">{m.error}</p>;
  if (!m.data) return <p>Cargando matriz…</p>;
  const d = m.data;
  if (!d.series) return <p className="muted">Los episodios de la serie aún se están descargando.</p>;
  const rows = onlyProblems
    ? d.rows.filter((r) => Object.values(r.cells).some((c) => c.state !== "present"))
    : d.rows;

  return (
    <div className="box">
      <h2>
        Episodios × variantes <span className="muted">· {d.series.title}</span>
      </h2>
      <p>
        {d.columns.map((c) => {
          const s = d.summary[String(c.id)];
          return (
            <span key={c.id} className="pill">
              {c.variant_label || c.label}: {s?.present ?? 0} ✓ · {s?.missing ?? 0} faltan
              {s?.duplicate ? ` · ${s.duplicate} duplicados` : ""}
              {s?.conflict ? ` · ${s.conflict} conflictos` : ""}
              {s?.low ? ` · ${s.low} dudosos` : ""}
            </span>
          );
        })}
      </p>
      <label>
        <input type="checkbox" checked={onlyProblems} onChange={(e) => setOnlyProblems(e.target.checked)} /> Solo
        episodios con problemas
      </label>
      <table className="matrix">
        <thead>
          <tr>
            <th scope="col">Episodio</th>
            <th scope="col">Abs.</th>
            <th scope="col">Título</th>
            {d.columns.map((c) => (
              <th scope="col" key={c.id}>
                <a href={`#/series/${c.id}`}>{c.variant_label || c.label}</a>
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((r) => (
            <tr key={`${r.season}-${r.episode}`}>
              <td>
                S{String(r.season).padStart(2, "0")}E{String(r.episode).padStart(2, "0")}
              </td>
              <td>{r.absolute ?? ""}</td>
              <td>{r.title}</td>
              {d.columns.map((c) => {
                const cell = r.cells[String(c.id)];
                const tip = cell.files
                  .map((f) => {
                    const mp = d.mappings[String(f)];
                    return `${names.get(f) ?? f}${mp ? ` (${mp.method}${mp.author === "user" ? ", manual" : ""})` : ""}`;
                  })
                  .join("\n");
                return (
                  <td key={c.id} className={`cell-${cell.state}`} title={tip}>
                    {STATE_LABEL[cell.state]}
                  </td>
                );
              })}
            </tr>
          ))}
        </tbody>
      </table>
      <UnmappedList
        items={[
          ...d.unmapped.map((u) => ({ id: u.id, name: u.relpath.split("/").pop() ?? u.relpath, why: "sin episodio" })),
          ...Object.values(d.orphans)
            .flat()
            .map((id) => ({ id, name: names.get(id) ?? String(id), why: "episodio que no existe en este orden" })),
        ]}
        onChange={m.reload}
      />
    </div>
  );
}

function UnmappedList({ items, onChange }: { items: { id: number; name: string; why: string }[]; onChange: () => void }) {
  const [draft, setDraft] = useState<Record<number, { s: string; e: string }>>({});
  const [msg, setMsg] = useState<string | null>(null);
  if (items.length === 0) return null;
  const save = async (id: number) => {
    const v = draft[id];
    if (!v) return;
    try {
      await api.put(`/api/mappings/${id}`, { season: Number(v.s), episode: Number(v.e) });
      setMsg("Guardado");
      onChange();
    } catch (e) {
      setMsg((e as Error).message);
    }
  };
  return (
    <details open>
      <summary>{items.length} ficheros por asignar</summary>
      <table>
        <tbody>
          {items.map((it) => (
            <tr key={it.id}>
              <td>{it.name}</td>
              <td className="muted">{it.why}</td>
              <td>
                <input
                  size={3}
                  aria-label={`Temporada de ${it.name}`}
                  placeholder="T"
                  value={draft[it.id]?.s ?? ""}
                  onChange={(e) => setDraft({ ...draft, [it.id]: { s: e.target.value, e: draft[it.id]?.e ?? "" } })}
                />
                <input
                  size={4}
                  aria-label={`Episodio de ${it.name}`}
                  placeholder="E"
                  value={draft[it.id]?.e ?? ""}
                  onChange={(e) => setDraft({ ...draft, [it.id]: { s: draft[it.id]?.s ?? "", e: e.target.value } })}
                />
                <button type="button" onClick={() => void save(it.id)}>
                  Asignar
                </button>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
      {msg && <p>{msg}</p>}
    </details>
  );
}
