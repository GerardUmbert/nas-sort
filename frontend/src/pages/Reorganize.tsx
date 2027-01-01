import { useState } from "react";
import { api, formatBytes, formatCount, qs, type Status } from "../api";
import { useApi, waitForJob } from "../hooks";
import { errorText } from "./Runs";

// Reorganizar los originales (D-047..D-049): mover cada fichero del origen a la misma estructura
// que su enlace en la librería. Solo rename dentro de la misma raíz; nunca copia ni sobrescribe.

type ReorgPlan = {
  id: number;
  created_at: string;
  root_id: number;
  root_path: string;
  subdir: string;
  prefix: string | null;
  remove_empty: boolean;
  hash: string;
  status: "ready" | "blocked" | "applied" | string;
  author: string;
  stats: Record<string, number>;
  warnings: string[];
};

type ReorgOp = {
  seq: number;
  op: "mkdir" | "rename" | "relink" | "rmdir";
  src: string | null;
  dst: string;
  size: number | null;
  conflict: string | null;
};

type Check = { id: string; ok: boolean; level: "error" | "warning" | "info"; message: string };
type Preflight = { ok: boolean; renames: number; hash: string; checks: Check[] };

const OP_LABEL: Record<ReorgOp["op"], string> = {
  mkdir: "carpeta nueva",
  rename: "mover",
  relink: "reapuntar enlace",
  rmdir: "quitar carpeta vacía",
};

const STAT_LABEL: Record<string, string> = {
  renames: "ficheros a mover",
  relinks: "enlaces a reapuntar",
  mkdirs: "carpetas nuevas",
  rmdirs: "carpetas que quedarán vacías y se quitan",
  conflicts: "conflictos",
  in_place: "ya están en su sitio",
  missing: "originales que ya no están (fuera)",
  links_changed: "enlaces cambiados a mano (fuera)",
  not_scanned: "originales sin escanear (fuera)",
};

const STATUS_LABEL: Record<string, string> = {
  ready: "listo",
  blocked: "bloqueado por conflictos",
  applied: "aplicado",
};

export function ReorganizePage({ args }: { args: string[] }) {
  const id = args[0] ? Number(args[0]) : null;
  return id ? <ReorgDetail id={id} /> : <ReorgList />;
}

function ReorgList() {
  const status = useApi<Status>("/api/status");
  const plans = useApi<ReorgPlan[]>("/api/reorganize/plans");
  const sources = status.data?.roots.filter((r) => r.kind === "source" && r.origin === "mount") ?? [];
  const [rootId, setRootId] = useState<number | "">("");
  const [subdir, setSubdir] = useState("Organizado");
  const [prefix, setPrefix] = useState("");
  const [removeEmpty, setRemoveEmpty] = useState(true);
  const [msg, setMsg] = useState<string | null>(null);
  const root = rootId === "" ? sources[0]?.id : rootId;

  const draft = async () => {
    if (root == null) return;
    setMsg("Calculando…");
    try {
      const p = await api.post<ReorgPlan>("/api/reorganize/plans", {
        root_id: root,
        subdir,
        prefix: prefix || null,
        remove_empty: removeEmpty,
      });
      window.location.hash = `#/reorganizar/${p.id}`;
    } catch (e) {
      setMsg(errorText(e));
    }
  };

  return (
    <section>
      <h1>Reorganizar originales</h1>
      <p className="muted">
        Cuando la librería de enlaces ya está bien, esto mueve los ficheros <strong>reales</strong> del origen a la
        misma estructura (carpetas y nombres de la librería), y vuelve a apuntar cada enlace a su nueva ruta. Jellyfin
        no nota nada. Solo usa <code>rename</code> dentro de la misma raíz: no copia, no sobrescribe y no cambia de
        disco. Todo queda en el journal y se puede deshacer desde <a href="#/ejecuciones">Ejecuciones</a>.
      </p>
      {status.data?.mode !== "reorganize" && (
        <p className="warn">
          Ahora el contenedor no puede mover nada: calcular el plan sí, aplicarlo no. Para aplicarlo hay que arrancar
          con <code>NASSORT_MODE=reorganize</code> y montar el origen con escritura (<code>rw</code>). Cuando acabes,
          vuelve a <code>ro</code>.
        </p>
      )}
      <div className="box">
        <h2>Nuevo plan</h2>
        {sources.length === 0 ? (
          <p className="muted">No hay ninguna raíz de origen montada.</p>
        ) : (
          <>
            <div className="row">
              <label>
                Origen{" "}
                <select value={root ?? ""} onChange={(e) => setRootId(Number(e.target.value))}>
                  {sources.map((r) => (
                    <option key={r.id} value={r.id}>
                      {r.path}
                    </option>
                  ))}
                </select>
              </label>
              <label>
                Subcarpeta{" "}
                <input value={subdir} onChange={(e) => setSubdir(e.target.value)} size={20} placeholder="(la raíz)" />
              </label>
            </div>
            <div className="row">
              <label>
                Solo esta carpeta de la librería (opcional){" "}
                <input
                  value={prefix}
                  onChange={(e) => setPrefix(e.target.value)}
                  placeholder="Series/Nombre (año) [tmdbid-N]"
                  size={45}
                />
              </label>
            </div>
            <label>
              <input type="checkbox" checked={removeEmpty} onChange={(e) => setRemoveEmpty(e.target.checked)} /> Quitar
              las carpetas del origen que queden vacías
            </label>
            <p className="muted">
              Los ficheros irán a{" "}
              <code>
                {sources.find((r) => r.id === root)?.path}/{subdir ? `${subdir}/` : ""}Series/…
              </code>
              . Lo que no tiene enlace se queda donde está.
            </p>
            <button type="button" onClick={() => void draft()}>
              Calcular plan (no mueve nada)
            </button>
          </>
        )}
        {msg && <p>{msg}</p>}
      </div>

      {plans.error && <p className="error">{plans.error}</p>}
      {plans.data && plans.data.length > 0 && (
        <table>
          <thead>
            <tr>
              <th scope="col">Plan</th>
              <th scope="col">Fecha</th>
              <th scope="col">Origen</th>
              <th scope="col">A mover</th>
              <th scope="col">Conflictos</th>
              <th scope="col">Estado</th>
            </tr>
          </thead>
          <tbody>
            {plans.data.map((p) => (
              <tr key={p.id}>
                <td>
                  <a href={`#/reorganizar/${p.id}`}>#{p.id}</a> <span className="muted">{p.author}</span>
                </td>
                <td>{p.created_at.slice(0, 16).replace("T", " ")}</td>
                <td>
                  <code>
                    {p.root_path}
                    {p.subdir ? `/${p.subdir}` : ""}
                  </code>
                  {p.prefix && <div className="muted">{p.prefix}</div>}
                </td>
                <td>{formatCount(p.stats.renames ?? 0)}</td>
                <td className={p.stats.conflicts ? "error" : ""}>{formatCount(p.stats.conflicts ?? 0)}</td>
                <td>{STATUS_LABEL[p.status] ?? p.status}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </section>
  );
}

function ReorgDetail({ id }: { id: number }) {
  const plan = useApi<ReorgPlan>(`/api/reorganize/plans/${id}`, [id]);
  const [op, setOp] = useState<ReorgOp["op"] | "">("rename");
  const [problems, setProblems] = useState(false);

  if (plan.error) return <p className="error">{plan.error}</p>;
  if (!plan.data) return <p>Cargando…</p>;
  const p = plan.data;
  const shown = Object.entries(p.stats).filter(([k, v]) => STAT_LABEL[k] && v);

  return (
    <section>
      <p>
        <a href="#/reorganizar">← Reorganizar originales</a>
      </p>
      <h1>
        Reorganización #{p.id} <span className="muted">· {STATUS_LABEL[p.status] ?? p.status}</span>
      </h1>
      <p className="muted">
        Origen{" "}
        <code>
          {p.root_path}
          {p.subdir ? `/${p.subdir}` : ""}
        </code>
        {p.prefix ? (
          <>
            {" "}
            · solo <code>{p.prefix}</code>
          </>
        ) : null}{" "}
        · {formatBytes(p.stats.bytes ?? 0)} sin copiar · hash <code>{p.hash.slice(0, 16)}</code>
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
      {p.status !== "applied" && <ApplyBox plan={p} onDone={plan.reload} />}

      <h2>Operaciones</h2>
      <div className="row">
        <label>
          Tipo{" "}
          <select value={op} onChange={(e) => setOp(e.target.value as ReorgOp["op"] | "")}>
            <option value="">todas</option>
            {Object.entries(OP_LABEL).map(([k, v]) => (
              <option key={k} value={k}>
                {v}
              </option>
            ))}
          </select>
        </label>
        <label>
          <input type="checkbox" checked={problems} onChange={(e) => setProblems(e.target.checked)} /> Solo conflictos
        </label>
      </div>
      <OpsTable planId={id} op={op || null} problems={problems} />
    </section>
  );
}

function ApplyBox({ plan, onDone }: { plan: ReorgPlan; onDone: () => void }) {
  const [pf, setPf] = useState<Preflight | null>(null);
  const [confirm, setConfirm] = useState("");
  const [msg, setMsg] = useState<string | null>(null);
  const [job, setJob] = useState<number | null>(null);

  const check = async () => {
    setMsg(null);
    setConfirm("");
    try {
      setPf(await api.post<Preflight>(`/api/reorganize/plans/${plan.id}/preflight`));
    } catch (e) {
      setMsg(errorText(e));
    }
  };
  const apply = async () => {
    setMsg("Moviendo…");
    try {
      const r = await api.post<{ job_id: number }>(`/api/reorganize/plans/${plan.id}/execute`, {
        confirm: Number(confirm),
      });
      setJob(r.job_id);
      const done = await waitForJob(r.job_id);
      setMsg(done.status === "done" ? done.message : (done.error ?? done.status));
      setPf(null);
      onDone();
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
      <h2>Mover los originales</h2>
      <p className="warn">
        Esto cambia las rutas de tus ficheros reales. Cualquier otro programa que los use por su ruta antigua (otro
        Jellyfin, Sonarr, Radarr, un cliente de torrents que aún los comparte…) dejará de encontrarlos. Para
        deshacerlo, <a href="#/ejecuciones">Ejecuciones</a>.
      </p>
      <button type="button" onClick={() => void check()} disabled={job != null}>
        Comprobar antes de mover
      </button>
      {pf && (
        <>
          <ul className="checks">
            {pf.checks.map((c) => (
              <li key={c.id} className={c.ok ? (c.level === "info" ? "muted" : "") : c.level === "error" ? "error" : "warn"}>
                {c.ok ? (c.level === "warning" ? "!" : "✓") : c.level === "error" ? "✗" : "!"} {c.message}
              </li>
            ))}
          </ul>
          {pf.ok ? (
            <div className="row">
              <label>
                Escribe {pf.renames} para mover {formatCount(pf.renames)} ficheros{" "}
                <input value={confirm} onChange={(e) => setConfirm(e.target.value)} size={8} inputMode="numeric" />
              </label>
              <button
                type="button"
                className="danger"
                disabled={job != null || Number(confirm) !== pf.renames}
                onClick={() => void apply()}
              >
                Mover los originales
              </button>
              {job != null && (
                <button type="button" onClick={() => void cancel()}>
                  Parar
                </button>
              )}
            </div>
          ) : (
            <p className="error">Corrige lo marcado con ✗ para poder mover.</p>
          )}
        </>
      )}
      {msg && <p>{msg}</p>}
    </div>
  );
}

function OpsTable({ planId, op, problems }: { planId: number; op: string | null; problems: boolean }) {
  const url = `/api/reorganize/plans/${planId}/ops${qs({ op, conflicts_only: problems || undefined, limit: 500 })}`;
  const first = useApi<{ items: ReorgOp[]; next_after: number | null }>(url, [url]);
  const [extra, setExtra] = useState<{ url: string; items: ReorgOp[]; next: number | null }>({
    url: "",
    items: [],
    next: null,
  });
  const mine = extra.url === url ? extra : { url, items: [], next: null };
  const items = [...(first.data?.items ?? []), ...mine.items];
  const cursor = mine.items.length ? mine.next : (first.data?.next_after ?? null);
  const more = async () => {
    if (cursor == null) return;
    const page = await api.get<{ items: ReorgOp[]; next_after: number | null }>(`${url}&after_seq=${cursor}`);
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
            <th scope="col">Problema</th>
          </tr>
        </thead>
        <tbody>
          {items.map((o) => (
            <tr key={o.seq}>
              <td className="muted">{o.seq}</td>
              <td>{OP_LABEL[o.op]}</td>
              <td>
                <code>{o.dst}</code>
                {o.src && (
                  <div className="muted">
                    {o.op === "relink" ? "apuntaba a " : "desde "}
                    {o.src}
                  </div>
                )}
              </td>
              <td className="error">{o.conflict ?? ""}</td>
            </tr>
          ))}
        </tbody>
      </table>
      {items.length === 0 && first.data && <p className="muted">Nada.</p>}
      {cursor != null && (
        <button type="button" onClick={() => void more()}>
          Cargar más
        </button>
      )}
    </>
  );
}
