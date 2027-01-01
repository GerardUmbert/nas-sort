import { useState } from "react";
import { api, formatBytes, formatCount, qs } from "../api";
import { useApi, waitForJob } from "../hooks";
import { errorText } from "./Runs";

type PlanRow = {
  id: number;
  created_at: string;
  layout: string;
  hash: string;
  status: "ready" | "blocked" | string;
  author: string;
  dest_path: string | null;
  stats: Record<string, number>;
  scope: { group_ids?: number[] | null; root_id?: number | null };
  warnings: string[];
};

type PlanOp = {
  seq: number;
  op: "mkdir" | "symlink" | "copy_small_file" | "write_nfo";
  dst_relpath: string;
  src_relpath: string | null;
  payload: { target?: string; source?: string; size?: number; content?: string };
  conflict: string | null;
  warning: string | null;
};

type Folder = { path: string; mkdir?: number; symlink?: number; copy_small_file?: number; conflicts: number };

const OP_LABEL: Record<PlanOp["op"], string> = {
  mkdir: "carpeta",
  symlink: "enlace",
  copy_small_file: "copia",
  write_nfo: "NFO",
};

const STAT_LABEL: Record<string, string> = {
  series: "series",
  movies: "películas",
  symlinks: "enlaces",
  copies: "copias (subtítulos e imágenes)",
  nfos: "NFO",
  dirs: "carpetas",
  conflicts: "conflictos",
  warnings: "avisos",
  skipped_unidentified: "grupos sin identificar (fuera)",
  skipped_ignored: "grupos ignorados (fuera)",
  skipped_unmapped: "vídeos sin episodio (fuera)",
  skipped_low: "mapeos dudosos (fuera)",
  subtitles_unmatched: "subtítulos sin vídeo (fuera)",
  images_skipped: "imágenes sin nombre conocido (fuera)",
  skipped_large: "ficheros pequeños demasiado grandes (fuera)",
  merged_works: "obras con variantes juntas como versiones",
};

export function PlanPage({ args }: { args: string[] }) {
  const id = args[0] ? Number(args[0]) : null;
  return id ? <PlanDetail id={id} /> : <PlanList />;
}

function PlanList() {
  const plans = useApi<PlanRow[]>("/api/plans");
  const [msg, setMsg] = useState<string | null>(null);
  const [layout, setLayout] = useState<"split" | "versions">("split");

  const create = async () => {
    setMsg("Calculando el plan…");
    try {
      const r = await api.post<{ job_id: number }>("/api/plans", { layout });
      const job = await waitForJob(r.job_id);
      setMsg(job.status === "done" ? job.message : (job.error ?? job.status));
      plans.reload();
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  return (
    <section>
      <h1>Plan</h1>
      <p className="muted">
        Un plan describe la librería ordenada que se crearía: carpetas, enlaces a los originales,
        subtítulos y NFO. Generarlo no escribe nada. Para el piloto, genera el plan de una sola serie
        desde su detalle.
      </p>
      <div className="row">
        <select value={layout} onChange={(e) => setLayout(e.target.value as "split" | "versions")} aria-label="Layout">
          <option value="split">Una carpeta por variante</option>
          <option value="versions">Variantes como versiones (una carpeta por obra)</option>
        </select>
        <button type="button" onClick={() => void create()}>
          Generar plan de todas las series identificadas
        </button>
        {msg && <span>{msg}</span>}
      </div>
      {plans.error && <p className="error">{plans.error}</p>}
      <table>
        <thead>
          <tr>
            <th scope="col">Plan</th>
            <th scope="col">Fecha</th>
            <th scope="col">Alcance</th>
            <th scope="col">Enlaces</th>
            <th scope="col">Conflictos</th>
            <th scope="col">Estado</th>
          </tr>
        </thead>
        <tbody>
          {plans.data?.map((p) => (
            <tr key={p.id}>
              <td>
                <a href={`#/plan/${p.id}`}>#{p.id}</a> <code className="muted">{p.hash.slice(0, 10)}</code>
              </td>
              <td>{p.created_at.slice(0, 16).replace("T", " ")}</td>
              <td>
                {p.scope.group_ids ? `${p.scope.group_ids.length} grupo(s)` : "todo"}
                {p.layout === "versions" ? " · versiones" : ""}
              </td>
              <td>{formatCount(p.stats.symlinks ?? 0)}</td>
              <td className={p.stats.conflicts ? "error" : ""}>{formatCount(p.stats.conflicts ?? 0)}</td>
              <td>{p.status === "blocked" ? "bloqueado" : "listo"}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </section>
  );
}

function PlanDetail({ id }: { id: number }) {
  const plan = useApi<PlanRow>(`/api/plans/${id}`, [id]);
  const folders = useApi<Folder[]>(`/api/plans/${id}/folders`, [id]);
  const [prefix, setPrefix] = useState<string | null>(null);
  const [problems, setProblems] = useState(false);

  if (plan.error) return <p className="error">{plan.error}</p>;
  if (!plan.data) return <p>Cargando…</p>;
  const p = plan.data;
  const shown = Object.entries(p.stats).filter(([k, v]) => STAT_LABEL[k] && v);

  return (
    <section>
      <p>
        <a href="#/plan">← Planes</a>
      </p>
      <h1>
        Plan #{p.id} <span className="muted">· {p.status === "blocked" ? "bloqueado por conflictos" : "listo"}</span>
      </h1>
      <p className="muted">
        {p.layout === "versions" ? "Variantes como versiones" : "Una carpeta por variante"} · Destino:{" "}
        <code>{p.dest_path ?? "(sin raíz de destino: rutas relativas)"}</code> · hash{" "}
        <code>{p.hash.slice(0, 16)}</code> · {formatBytes(p.stats.bytes_linked ?? 0)} enlazados sin copiar
      </p>
      {p.warnings.map((w) => (
        <p key={w} className="warn">
          {w}
        </p>
      ))}
      <ul>
        {shown.map(([k, v]) => (
          <li key={k} className={k === "conflicts" ? "error" : ""}>
            {formatCount(v)} {STAT_LABEL[k]}
          </li>
        ))}
      </ul>
      <p>
        Exportar:{" "}
        {(["csv", "json", "sh"] as const).map((fmt) => (
          <a key={fmt} href={`/api/plans/${id}/export?fmt=${fmt}`} download>
            {fmt.toUpperCase()}{" "}
          </a>
        ))}
        <span className="muted">· el .sh hace lo mismo con ln -s y nunca sobrescribe.</span>
      </p>
      <ApplyBox plan={p} />

      <h2>Carpetas</h2>
      <label>
        <input type="checkbox" checked={problems} onChange={(e) => setProblems(e.target.checked)} /> Solo
        operaciones con conflicto o aviso
      </label>
      <table>
        <thead>
          <tr>
            <th scope="col">Carpeta</th>
            <th scope="col">Enlaces</th>
            <th scope="col">Copias</th>
            <th scope="col">Conflictos</th>
          </tr>
        </thead>
        <tbody>
          {folders.data?.map((f) => (
            <tr key={f.path} aria-selected={prefix === f.path}>
              <td>
                <button type="button" className="link" onClick={() => setPrefix(prefix === f.path ? null : f.path)}>
                  {f.path}
                </button>
              </td>
              <td>{formatCount(f.symlink ?? 0)}</td>
              <td>{formatCount(f.copy_small_file ?? 0)}</td>
              <td className={f.conflicts ? "error" : ""}>{formatCount(f.conflicts)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {(prefix || problems) && <OpsTable planId={id} prefix={prefix} problems={problems} />}
    </section>
  );
}

type Check = { id: string; ok: boolean; level: "error" | "warning" | "info"; message: string };
type Preflight = { ok: boolean; ops: number; dest: string | null; checks: Check[] };

function ApplyBox({ plan }: { plan: PlanRow }) {
  const [pf, setPf] = useState<Preflight | null>(null);
  const [confirm, setConfirm] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [job, setJob] = useState<number | null>(null);

  const check = async () => {
    setMsg(null);
    setConfirm("");
    try {
      setPf(await api.post<Preflight>(`/api/plans/${plan.id}/preflight`));
    } catch (e) {
      setMsg(errorText(e));
    }
  };
  const apply = async () => {
    setMsg("Aplicando…");
    try {
      const r = await api.post<{ job_id: number }>(`/api/plans/${plan.id}/execute`, { confirm: Number(confirm) });
      setJob(r.job_id);
      const done = await waitForJob(r.job_id);
      setMsg(done.status === "done" ? done.message : (done.error ?? done.status));
      setPf(null);
    } catch (e) {
      setMsg(errorText(e));
    } finally {
      setJob(null);
    }
  };
  const cancel = async () => {
    if (job != null) await api.del(`/api/jobs/${job}`).catch(() => undefined);
  };

  return (
    <div className="box">
      <h2>Aplicar</h2>
      <p className="muted">
        Crea en el destino las carpetas, los enlaces y las copias del plan a través del FS Guard: nunca
        sobrescribe, nunca toca los originales y todo queda en el journal para poder deshacerlo desde{" "}
        <a href="#/ejecuciones">Ejecuciones</a>.
      </p>
      <button type="button" onClick={() => void check()} disabled={job != null}>
        Comprobar antes de aplicar
      </button>
      {pf && (
        <>
          <ul className="checks">
            {pf.checks.map((c) => (
              <li key={c.id} className={c.ok ? (c.level === "info" ? "muted" : "") : c.level === "error" ? "error" : "warn"}>
                {c.ok ? "✓" : c.level === "error" ? "✗" : "!"} {c.message}
              </li>
            ))}
          </ul>
          {pf.ok ? (
            <div className="row">
              <label>
                Escribe {pf.ops} para aplicar {formatCount(pf.ops)} operaciones{" "}
                <input value={confirm} onChange={(e) => setConfirm(e.target.value)} size={8} inputMode="numeric" />
              </label>
              <button
                type="button"
                className="danger"
                disabled={job != null || Number(confirm) !== pf.ops}
                onClick={() => void apply()}
              >
                Aplicar en {pf.dest}
              </button>
              {job != null && (
                <button type="button" onClick={() => void cancel()}>
                  Cancelar
                </button>
              )}
            </div>
          ) : (
            <p className="error">Corrige lo marcado con ✗ para poder aplicar.</p>
          )}
        </>
      )}
      {msg && <p>{msg}</p>}
    </div>
  );
}

function OpsTable({ planId, prefix, problems }: { planId: number; prefix: string | null; problems: boolean }) {
  const [extra, setExtra] = useState<PlanOp[]>([]);
  const [next, setNext] = useState<number | null>(null);
  const url = `/api/plans/${planId}/ops${qs({ prefix, conflicts_only: problems || undefined, limit: 500 })}`;
  const first = useApi<{ items: PlanOp[]; next_after: number | null }>(url, [url]);
  const items = [...(first.data?.items ?? []), ...extra];
  const cursor = extra.length ? next : (first.data?.next_after ?? null);

  const more = async () => {
    if (cursor == null) return;
    const page = await api.get<{ items: PlanOp[]; next_after: number | null }>(`${url}&after_seq=${cursor}`);
    setExtra([...extra, ...page.items]);
    setNext(page.next_after);
  };

  return (
    <>
      <h2>{prefix ?? "Conflictos y avisos"}</h2>
      <table>
        <thead>
          <tr>
            <th scope="col">Operación</th>
            <th scope="col">Destino</th>
            <th scope="col">Origen</th>
            <th scope="col">Problema</th>
          </tr>
        </thead>
        <tbody>
          {items.map((o) => (
            <tr key={o.seq}>
              <td>{OP_LABEL[o.op]}</td>
              <td>
                <code>{prefix ? o.dst_relpath.slice(prefix.length + 1) || "." : o.dst_relpath}</code>
              </td>
              <td className="muted">
                {o.op === "write_nfo" ? (
                  <details>
                    <summary>contenido</summary>
                    <pre>{o.payload.content}</pre>
                  </details>
                ) : (
                  (o.payload.target ?? o.payload.source ?? "")
                )}
              </td>
              <td className={o.conflict ? "error" : "warn"}>{o.conflict ?? o.warning ?? ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {cursor != null && (
        <button type="button" onClick={() => void more()}>
          Cargar más
        </button>
      )}
    </>
  );
}
