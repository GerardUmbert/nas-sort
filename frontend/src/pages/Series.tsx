import { useEffect, useState } from "react";
import { api, formatBytes, formatCount, qs } from "../api";
import { useApi, waitForJob } from "../hooks";
import { IdentificationPanel, MatrixView } from "./Identification";
import { VersionsPanel } from "./Versions";

export type GroupStats = {
  videos: number;
  episodes: number;
  first_ep?: number | null;
  last_ep?: number | null;
  bytes?: number | null;
  seasons?: number | null;
};

export type Identification = {
  decided_at?: string;
  provider: string;
  provider_id: string;
  ordering: string | null;
  language: string | null;
  confidence: number | null;
  source: string;
  author: string;
  title?: string | null;
  year?: number | null;
};

export type Group = {
  id: number;
  label: string;
  variant_label: string;
  status: "new" | "review" | "ok" | "ignored";
  media_type: "series" | "movie";
  source_dir: string;
  year: number | null;
  author: string;
  edited: number;
  context: { titles?: string[]; languages?: string[]; file_languages?: string[] };
  stats: GroupStats;
  identification: Identification | null;
};

type GroupFile = {
  id: number;
  relpath: string;
  size: number;
  kind: string;
  role: string;
  pinned: number;
  season: number | null;
  episode: number | null;
  episode_end: number | null;
  absolute: number | null;
  absolute_end: number | null;
  episode_title: string | null;
  title_guess: string | null;
  sub_lang: string | null;
  rule: string | null;
  confidence: number | null;
  tags: Record<string, string[]>;
};

type GroupDetail = Group & {
  files: GroupFile[];
  siblings: { id: number; label: string; variant_label: string; status: string }[];
};

const STATUS_LABEL: Record<Group["status"], string> = {
  new: "Nueva",
  review: "Revisar",
  ok: "Lista",
  ignored: "Ignorada",
};

export function SeriesPage({ args }: { args: string[] }) {
  const selected = args[0] ? Number(args[0]) : null;
  return selected ? <GroupDetailView id={selected} /> : <GroupList />;
}

function GroupList() {
  const [status, setStatus] = useState<string>("");
  const [type, setType] = useState<string>("");
  const [q, setQ] = useState("");
  const [items, setItems] = useState<Group[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = async (after: string | null) => {
    try {
      const page = await api.get<{ items: Group[]; next_cursor: string | null }>(
        `/api/groups${qs({ status, media_type: type, q, cursor: after, limit: 100 })}`,
      );
      setItems((prev) => (after ? [...prev, ...page.items] : page.items));
      setCursor(page.next_cursor);
      setError(null);
    } catch (e) {
      setError((e as Error).message);
    }
  };
  useEffect(() => {
    const t = setTimeout(() => void load(null), 200);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [status, type, q]);

  return (
    <section>
      <h1>Series</h1>
      <div className="row">
        <select value={status} onChange={(e) => setStatus(e.target.value)} aria-label="Estado">
          <option value="">Todos los estados</option>
          {Object.entries(STATUS_LABEL).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        <select value={type} onChange={(e) => setType(e.target.value)} aria-label="Tipo">
          <option value="">Series y películas</option>
          <option value="series">Series</option>
          <option value="movie">Películas</option>
        </select>
        <input
          value={q}
          onChange={(e) => setQ(e.target.value)}
          placeholder="Buscar por nombre o carpeta"
          aria-label="Buscar"
        />
      </div>
      {error && <p className="error">{error}</p>}
      <table>
        <thead>
          <tr>
            <th scope="col">Serie</th>
            <th scope="col">Variante</th>
            <th scope="col">Vídeos</th>
            <th scope="col">Episodios</th>
            <th scope="col">Identificación</th>
            <th scope="col">Estado</th>
          </tr>
        </thead>
        <tbody>
          {items.map((g) => (
            <tr key={g.id}>
              <td>
                <a href={`#/series/${g.id}`}>{g.label}</a>
                {g.year ? ` (${g.year})` : ""}
                {g.media_type === "movie" && <span className="muted"> · película</span>}
                <div className="muted">
                  <code>{g.source_dir || "(raíz)"}</code>
                </div>
              </td>
              <td>{g.variant_label || "—"}</td>
              <td>{formatCount(g.stats.videos)}</td>
              <td>
                {g.media_type === "movie"
                  ? "—"
                  : g.stats.first_ep != null
                    ? `${g.stats.first_ep}–${g.stats.last_ep}`
                    : formatCount(g.stats.episodes)}
              </td>
              <td>
                {g.identification
                  ? (g.identification.title ??
                    `${g.identification.provider.toUpperCase()} ${g.identification.provider_id}`)
                  : "—"}
              </td>
              <td>{STATUS_LABEL[g.status]}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {items.length === 0 && !error && (
        <p className="muted">No hay grupos. Escanea una fuente o sube un inventario.</p>
      )}
      {cursor && (
        <button type="button" onClick={() => void load(cursor)}>
          Cargar más
        </button>
      )}
    </section>
  );
}

function episodeLabel(f: GroupFile): string {
  if (f.season != null && f.episode != null) {
    const s = `S${String(f.season).padStart(2, "0")}E${String(f.episode).padStart(2, "0")}`;
    return f.episode_end ? `${s}-E${String(f.episode_end).padStart(2, "0")}` : s;
  }
  if (f.season != null) return `S${String(f.season).padStart(2, "0")} (sin número)`;
  if (f.absolute != null) return f.absolute_end ? `#${f.absolute}-${f.absolute_end}` : `#${f.absolute}`;
  return "—";
}

function GroupDetailView({ id }: { id: number }) {
  const group = useApi<GroupDetail>(`/api/groups/${id}`, [id]);
  const [label, setLabel] = useState("");
  const [variant, setVariant] = useState("");
  const [selected, setSelected] = useState<Set<number>>(new Set());
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    if (group.data) {
      setLabel(group.data.label);
      setVariant(group.data.variant_label);
      setSelected(new Set());
    }
  }, [group.data]);

  const patch = async (body: Record<string, unknown>) => {
    try {
      const next = await api.patch<GroupDetail>(`/api/groups/${id}`, body);
      setMsg("Guardado");
      if (next.id !== id) window.location.hash = `#/series/${next.id}`;
      else group.setData(next);
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  if (group.error) return <p className="error">{group.error}</p>;
  if (!group.data) return <p>Cargando…</p>;
  const g = group.data;
  const videos = g.files.filter((f) => f.role === "video");
  const extras = g.files.filter((f) => f.role === "extra");
  const others = g.files.filter((f) => f.role !== "video" && f.role !== "extra");

  return (
    <section>
      <p>
        <a href="#/series">← Series</a>
      </p>
      <h1>
        {g.label} {g.variant_label && <span className="muted">· {g.variant_label}</span>}
      </h1>
      <p className="muted">
        <code>{g.source_dir || "(raíz)"}</code> · {formatCount(videos.length)} vídeos ·{" "}
        {formatBytes(videos.reduce((a, f) => a + f.size, 0))} · autor {g.author}
        {g.context.titles?.length ? ` · títulos en ficheros: ${g.context.titles.join(", ")}` : ""}
      </p>

      <form
        className="row"
        onSubmit={(e) => {
          e.preventDefault();
          void patch({ label, variant_label: variant });
        }}
      >
        <input value={label} onChange={(e) => setLabel(e.target.value)} aria-label="Nombre de la serie" />
        <input value={variant} onChange={(e) => setVariant(e.target.value)} aria-label="Variante" placeholder="Variante" />
        <button type="submit">Guardar nombre</button>
        <select value={g.status} onChange={(e) => void patch({ status: e.target.value })} aria-label="Estado">
          {Object.entries(STATUS_LABEL).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
        {msg && <span>{msg}</span>}
      </form>

      <IdentificationPanel
        key={`${g.id}-${g.identification?.provider_id ?? ""}-${g.identification?.ordering ?? ""}`}
        groupId={g.id}
        label={g.label}
        mediaType={g.media_type}
        ident={g.identification}
        onChange={group.reload}
      />
      {g.identification && (
        <div className="row">
          {(["split", "versions"] as const).map((layout) => (
            <button
              key={layout}
              type="button"
              title={
                layout === "split"
                  ? "Una carpeta por variante (HD, SD…)"
                  : "Una sola carpeta; las variantes de la misma identificación como versiones de Jellyfin"
              }
              onClick={async () => {
                setMsg("Calculando el plan…");
                try {
                  const ids = [g.id, ...g.siblings.map((s) => s.id)];
                  const r = await api.post<{ job_id: number }>("/api/plans", { group_ids: ids, layout });
                  const job = await waitForJob(r.job_id);
                  if (job.status !== "done") return setMsg(job.error ?? job.status);
                  const plans = await api.get<{ id: number }[]>("/api/plans?limit=1");
                  window.location.hash = `#/plan/${plans[0].id}`;
                } catch (e) {
                  setMsg((e as Error).message);
                }
              }}
            >
              {layout === "split" ? "Plan de esta serie (carpetas por variante)" : "Plan con las variantes como versiones"}
            </button>
          ))}
        </div>
      )}
      {g.identification && <VersionsPanel key={`v-${g.id}`} groupId={g.id} />}
      {g.identification && g.media_type === "series" && (
        <MatrixView
          key={`m-${g.identification.provider_id}-${g.identification.ordering}-${g.identification.decided_at}`}
          groupId={g.id}
          files={g.files}
        />
      )}

      {g.siblings.length > 0 && (
        <div className="box">
          <strong>Otras variantes de la misma serie:</strong>{" "}
          {g.siblings.map((s) => (
            <span key={s.id}>
              <a href={`#/series/${s.id}`}>{s.variant_label || s.label}</a>{" "}
              <button
                type="button"
                title="Mover todos los ficheros de este grupo a esa variante"
                onClick={() => {
                  if (confirm(`¿Unir este grupo con «${s.variant_label || s.label}»?`))
                    void patch({ merge_into: s.id });
                }}
              >
                unir
              </button>{" "}
            </span>
          ))}
        </div>
      )}

      <div className="row">
        <button
          type="button"
          disabled={selected.size === 0}
          onClick={() => void patch({ split_files: [...selected] })}
        >
          Separar {selected.size || ""} seleccionados en un grupo nuevo
        </button>
      </div>

      <table>
        <thead>
          <tr>
            <th scope="col">
              <span className="sr-only">Seleccionar</span>
            </th>
            <th scope="col">Episodio</th>
            <th scope="col">Fichero</th>
            <th scope="col">Regla</th>
            <th scope="col">Etiquetas</th>
            <th scope="col">Tamaño</th>
          </tr>
        </thead>
        <tbody>
          {videos.map((f) => (
            <tr key={f.id}>
              <td>
                <input
                  type="checkbox"
                  aria-label={`Seleccionar ${f.relpath}`}
                  checked={selected.has(f.id)}
                  onChange={(e) => {
                    const next = new Set(selected);
                    if (e.target.checked) next.add(f.id);
                    else next.delete(f.id);
                    setSelected(next);
                  }}
                />
              </td>
              <td>{episodeLabel(f)}</td>
              <td>
                {f.relpath.split("/").pop()}
                {f.episode_title && <div className="muted">{f.episode_title}</div>}
              </td>
              <td title={`confianza ${Math.round((f.confidence ?? 0) * 100)} %`}>
                {f.rule}
                {f.pinned ? " · fijado" : ""}
              </td>
              <td>{Object.values(f.tags).flat().join(", ")}</td>
              <td>{formatBytes(f.size)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {extras.length > 0 && (
        <details>
          <summary>
            {extras.length} extras <span className="muted">(van a la carpeta extras/, sin episodio)</span>
          </summary>
          <ul>
            {extras.map((f) => (
              <li key={f.id}>{f.relpath.split("/").pop()}</li>
            ))}
          </ul>
        </details>
      )}
      {others.length > 0 && (
        <details>
          <summary>{others.length} subtítulos e imágenes</summary>
          <ul>
            {others.map((f) => (
              <li key={f.id}>
                {f.relpath.split("/").pop()} {f.sub_lang && <span className="muted">({f.sub_lang})</span>}
              </li>
            ))}
          </ul>
        </details>
      )}
    </section>
  );
}
