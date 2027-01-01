import { useState } from "react";
import { api, ApiError, formatCount, qs } from "../api";
import { useApi, waitForJob } from "../hooks";

export type Run = {
  id: number;
  plan_id: number | null;
  plan_hash: string | null;
  mode: "apply" | "undo";
  kind?: "links" | "reorganize";
  started_at: string;
  finished_at: string | null;
  status: string;
  author: string;
  source_run_id: number | null;
  dest_root: string | null;
  note: string | null;
  counts: Record<string, number>;
};

type RunOp = {
  seq: number;
  op: string;
  dst_path: string;
  src_path: string | null;
  link_target: string | null;
  state: "pending" | "done" | "failed" | "undone" | "skipped";
  error: string | null;
};

type Preview = {
  remove: number;
  gone: number;
  keep: number;
  kept: { seq: number; op: string; path: string; reason: string }[];
};

const STATUS: Record<string, string> = {
  running: "en marcha",
  done: "hecha",
  partial: "con fallos",
  failed: "fallida",
  cancelled: "cancelada",
  interrupted: "interrumpida",
};

const STATE: Record<RunOp["state"], string> = {
  pending: "pendiente",
  done: "hecha",
  failed: "fallida",
  undone: "deshecha",
  skipped: "sin cambios",
};

const OP: Record<string, string> = {
  mkdir: "carpeta",
  symlink: "enlace",
  copy_small_file: "copia",
  write_nfo: "NFO",
  remove_own_symlink: "quitar enlace",
  remove_own_file: "quitar fichero",
  rmdir_own_empty: "quitar carpeta",
  mkdir_source: "carpeta en el origen",
  rename_source: "mover original",
  relink_own_symlink: "reapuntar enlace",
  rmdir_empty_source: "quitar carpeta vacía del origen",
};

export function errorText(e: unknown): string {
  if (e instanceof ApiError && e.detail && typeof e.detail === "object") {
    const d = e.detail as { error?: string };
    if (d.error) return d.error;
  }
  return (e as Error).message;
}

function title(r: Run): string {
  if (r.mode === "undo") return `Deshacer #${r.source_run_id}${r.note ? ` (${r.note.replace(/^Deshacer /, "")})` : ""}`;
  if (r.note) return r.note;
  return r.plan_id ? `Aplicar plan #${r.plan_id}` : "Aplicar";
}

export function RunsPage({ args }: { args: string[] }) {
  const id = args[0] ? Number(args[0]) : null;
  return id ? <RunDetail id={id} /> : <RunList />;
}

function RunList() {
  const runs = useApi<Run[]>("/api/runs");
  return (
    <section>
      <h1>Ejecuciones</h1>
      <p className="muted">
        Cada vez que se aplica, se deshace o se repara algo queda aquí, operación a operación. Todo lo
        creado por una ejecución se puede deshacer; lo que alguien haya cambiado después se conserva.
      </p>
      {runs.error && <p className="error">{runs.error}</p>}
      <table>
        <thead>
          <tr>
            <th scope="col">Ejecución</th>
            <th scope="col">Inicio</th>
            <th scope="col">Estado</th>
            <th scope="col">Hechas</th>
            <th scope="col">Sin cambios</th>
            <th scope="col">Fallidas</th>
            <th scope="col">Deshechas</th>
          </tr>
        </thead>
        <tbody>
          {runs.data?.map((r) => (
            <tr key={r.id}>
              <td>
                <a href={`#/ejecuciones/${r.id}`}>#{r.id}</a> {title(r)}
              </td>
              <td>{r.started_at.slice(0, 16).replace("T", " ")}</td>
              <td className={r.status === "done" ? "" : "warn"}>{STATUS[r.status] ?? r.status}</td>
              <td>{formatCount(r.counts.done ?? 0)}</td>
              <td>{formatCount(r.counts.skipped ?? 0)}</td>
              <td className={r.counts.failed ? "error" : ""}>{formatCount(r.counts.failed ?? 0)}</td>
              <td>{formatCount(r.counts.undone ?? 0)}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {runs.data?.length === 0 && <p className="muted">Todavía no se ha aplicado nada.</p>}
    </section>
  );
}

function RunDetail({ id }: { id: number }) {
  const run = useApi<Run>(`/api/runs/${id}`, [id]);
  const [state, setState] = useState<RunOp["state"] | "">("");
  if (run.error) return <p className="error">{run.error}</p>;
  if (!run.data) return <p>Cargando…</p>;
  const r = run.data;
  return (
    <section>
      <p>
        <a href="#/ejecuciones">← Ejecuciones</a>
      </p>
      <h1>
        #{r.id} {title(r)} <span className="muted">· {STATUS[r.status] ?? r.status}</span>
      </h1>
      <p className="muted">
        {r.kind === "reorganize" ? "Origen" : "Destino"} <code>{r.dest_root ?? "—"}</code> · {r.started_at.slice(0, 19).replace("T", " ")}
        {r.finished_at ? ` → ${r.finished_at.slice(11, 19)}` : ""} · {r.author}
        {r.plan_id ? (
          <>
            {" "}
            · <a href={`#/plan/${r.plan_id}`}>plan #{r.plan_id}</a>
          </>
        ) : null}
      </p>
      <p>
        {Object.entries(r.counts).map(([k, v]) => (
          <span key={k} className="pill">
            {formatCount(v)} {STATE[k as RunOp["state"]] ?? k}
          </span>
        ))}
      </p>
      {r.mode === "apply" && r.status !== "running" && <UndoBox run={r} onDone={run.reload} />}
      <h2>Operaciones</h2>
      <label>
        Estado{" "}
        <select value={state} onChange={(e) => setState(e.target.value as RunOp["state"] | "")}>
          <option value="">todas</option>
          {Object.entries(STATE).map(([k, v]) => (
            <option key={k} value={k}>
              {v}
            </option>
          ))}
        </select>
      </label>
      <OpsList runId={id} state={state || null} />
    </section>
  );
}

function OpsList({ runId, state }: { runId: number; state: string | null }) {
  const url = `/api/runs/${runId}/ops${qs({ state, limit: 500 })}`;
  const first = useApi<{ items: RunOp[]; next_after: number | null }>(url, [url]);
  const [extra, setExtra] = useState<{ url: string; items: RunOp[]; next: number | null }>({
    url: "",
    items: [],
    next: null,
  });
  const mine = extra.url === url ? extra : { url, items: [], next: null };
  const items = [...(first.data?.items ?? []), ...mine.items];
  const cursor = mine.items.length ? mine.next : (first.data?.next_after ?? null);
  const more = async () => {
    if (cursor == null) return;
    const page = await api.get<{ items: RunOp[]; next_after: number | null }>(`${url}&after_seq=${cursor}`);
    setExtra({ url, items: [...mine.items, ...page.items], next: page.next_after });
  };
  return (
    <>
      <table>
        <thead>
          <tr>
            <th scope="col">#</th>
            <th scope="col">Operación</th>
            <th scope="col">Ruta</th>
            <th scope="col">Estado</th>
            <th scope="col">Detalle</th>
          </tr>
        </thead>
        <tbody>
          {items.map((o) => (
            <tr key={o.seq}>
              <td className="muted">{o.seq}</td>
              <td>{OP[o.op] ?? o.op}</td>
              <td>
                <code>{o.dst_path}</code>
                {o.op === "rename_source" && o.src_path && <div className="muted">← {o.src_path}</div>}
                {o.link_target && <div className="muted">→ {o.link_target}</div>}
              </td>
              <td className={o.state === "failed" ? "error" : ""}>{STATE[o.state]}</td>
              <td className="muted">{o.error ?? ""}</td>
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

function UndoBox({ run, onDone }: { run: Run; onDone: () => void }) {
  const reorg = run.kind === "reorganize";
  const [prefix, setPrefix] = useState("");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [confirm, setConfirm] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const check = async () => {
    setMsg(null);
    setConfirm("");
    try {
      setPreview(await api.post<Preview>(`/api/runs/${run.id}/undo/preview`, { prefix: prefix || null }));
    } catch (e) {
      setMsg(errorText(e));
    }
  };
  const undo = async () => {
    setBusy(true);
    setMsg("Deshaciendo…");
    try {
      const r = await api.post<{ job_id: number }>(`/api/runs/${run.id}/undo`, {
        prefix: prefix || null,
        confirm: Number(confirm),
      });
      const job = await waitForJob(r.job_id);
      setMsg(job.status === "done" ? job.message : (job.error ?? job.status));
      setPreview(null);
      onDone();
    } catch (e) {
      setMsg(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="box">
      <h2>Deshacer</h2>
      <p className="muted">
        {reorg
          ? "Devuelve cada original a la ruta que tenía y vuelve a apuntar los enlaces allí. Se deshace entera; lo que alguien haya movido después se conserva. Necesita seguir en modo reorganize."
          : "Quita, en orden inverso, lo que creó esta ejecución y sigue igual."}{" "}
        Primero se ve qué pasaría; nada se toca hasta confirmar.
      </p>
      <div className="row">
        {!reorg && (
          <label>
            Solo esta carpeta (opcional){" "}
            <input
              value={prefix}
              onChange={(e) => {
                setPrefix(e.target.value);
                setPreview(null);
              }}
              placeholder="Series/Nombre (año) [tmdbid-N]"
              size={50}
            />
          </label>
        )}
        <button type="button" onClick={() => void check()}>
          {reorg ? "Ver qué volvería a su sitio" : "Ver qué se quitaría"}
        </button>
      </div>
      {preview && (
        <>
          <p>
            {reorg ? "Volverían a su sitio" : "Se quitarían"} <strong>{formatCount(preview.remove)}</strong>{" "}
            {reorg ? "ficheros" : "entradas"} · {formatCount(preview.gone)} ya no están ·{" "}
            {formatCount(preview.keep)} se conservan
          </p>
          {preview.kept.length > 0 && (
            <details>
              <summary>Se conservan ({formatCount(preview.keep)})</summary>
              <ul>
                {preview.kept.map((k) => (
                  <li key={k.seq}>
                    <code>{k.path}</code> — {k.reason}
                  </li>
                ))}
              </ul>
            </details>
          )}
          {preview.remove > 0 && (
            <div className="row">
              <label>
                Escribe {preview.remove} para confirmar{" "}
                <input value={confirm} onChange={(e) => setConfirm(e.target.value)} size={8} inputMode="numeric" />
              </label>
              <button
                type="button"
                className="danger"
                disabled={busy || Number(confirm) !== preview.remove}
                onClick={() => void undo()}
              >
                Deshacer
              </button>
            </div>
          )}
        </>
      )}
      {msg && <p>{msg}</p>}
    </div>
  );
}
