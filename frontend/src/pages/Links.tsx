import { useEffect, useState } from "react";
import { api, formatCount, qs } from "../api";
import { useApi, waitForJob } from "../hooks";
import { errorText } from "./Runs";

type State = "ok" | "broken" | "changed" | "missing" | "repaired";

type Health = {
  run_id: number;
  seq: number;
  dst_path: string;
  target: string;
  state: State;
  candidate_file_id: number | null;
  candidate_path: string | null;
  checked_at: string;
};

type Page = {
  items: Health[];
  next_after: [number, number] | null;
  counts: Record<State, number>;
  checked_at: string | null;
};

const LABEL: Record<State, string> = {
  ok: "bien",
  broken: "rotos",
  changed: "cambiados",
  missing: "desaparecidos",
  repaired: "reparados",
};

const HELP: Record<State, string> = {
  ok: "El enlace apunta a su original y el original existe.",
  broken: "El original ya no está en esa ruta (se movió o se renombró fuera de nas-sort).",
  changed: "En esa ruta ya no está nuestro enlace: alguien lo cambió. No se toca.",
  missing: "El enlace ya no existe.",
  repaired: "Reparado en esta sesión de comprobación.",
};

type Schedule = {
  enabled: boolean;
  cron: string;
  timezone: string | null;
  next_run: string | null;
  last_skipped: string | null;
  last_auto: {
    id: number;
    status: string;
    started_at: string | null;
    finished_at: string | null;
    message: string | null;
    error: string | null;
  } | null;
};

const PRESETS: [string, string][] = [
  ["Cada día a las 4:00", "0 4 * * *"],
  ["Cada domingo a las 4:00", "0 4 * * 0"],
  ["El día 1 de cada mes a las 4:00", "0 4 1 * *"],
];

const when = (t: string | null | undefined) => (t ? t.slice(0, 16).replace("T", " ") : "—");

function ScheduleBox() {
  const sched = useApi<Schedule>("/api/links/schedule");
  const [cron, setCron] = useState<string | null>(null);
  const [enabled, setEnabled] = useState<boolean | null>(null);
  const [preview, setPreview] = useState<{ upcoming: string[] } | null>(null);
  const [previewError, setPreviewError] = useState<string | null>(null);
  const [msg, setMsg] = useState<string | null>(null);
  const expr = cron ?? sched.data?.cron ?? "";
  const on = enabled ?? sched.data?.enabled ?? false;
  const dirty = (cron !== null && cron !== sched.data?.cron) || (enabled !== null && enabled !== sched.data?.enabled);

  useEffect(() => {
    if (!expr.trim()) return;
    const t = setTimeout(() => {
      api
        .get<{ upcoming: string[] }>(`/api/links/schedule/preview${qs({ cron: expr })}`)
        .then((p) => {
          setPreview(p);
          setPreviewError(null);
        })
        .catch((e) => {
          setPreview(null);
          setPreviewError(errorText(e));
        });
    }, 300);
    return () => clearTimeout(t);
  }, [expr]);

  const save = async () => {
    try {
      const next = await api.put<Schedule>("/api/links/schedule", { enabled: on, cron: expr });
      sched.setData(next);
      setCron(null);
      setEnabled(null);
      setMsg("Guardado");
    } catch (e) {
      setMsg(errorText(e));
    }
  };

  const s = sched.data;
  return (
    <details className="card" open={s?.enabled}>
      <summary>
        <strong>Comprobación programada</strong>{" "}
        <span className="muted">
          {s ? (s.enabled ? `encendida · próxima: ${when(s.next_run)}` : "apagada") : "…"}
        </span>
      </summary>
      <p className="muted">
        nas-sort comprueba los enlaces solo, a la hora que elijas, y avisa en la cabecera si encuentra alguno roto.
        No repara nada por su cuenta. Apágala si no quieres que despierte los discos del array. Si el contenedor está
        apagado a esa hora, esa comprobación se salta.
      </p>
      <div className="form">
        <label>
          <span>Comprobar automáticamente</span>
          <input type="checkbox" checked={on} onChange={(e) => setEnabled(e.target.checked)} />
        </label>
        <label>
          <span>
            Cuándo (cron: minuto hora día-del-mes mes día-de-la-semana
            {s?.timezone ? `, hora del contenedor: ${s.timezone}` : ""})
          </span>
          <input value={expr} spellCheck={false} onChange={(e) => setCron(e.target.value)} />
        </label>
        <div className="row">
          {PRESETS.map(([label, value]) => (
            <button key={value} type="button" className="link" onClick={() => setCron(value)}>
              {label}
            </button>
          ))}
        </div>
        {previewError ? (
          <p className="error">{previewError}</p>
        ) : (
          preview && <p className="muted">Próximas: {preview.upcoming.map(when).join(" · ")}</p>
        )}
        <div className="row">
          <button type="button" disabled={!dirty || !!previewError} onClick={() => void save()}>
            Guardar
          </button>
          {msg && <span>{msg}</span>}
        </div>
      </div>
      {s?.last_auto && (
        <p className="muted">
          Última automática: {when(s.last_auto.started_at)} · {s.last_auto.status}
          {s.last_auto.message ? ` · ${s.last_auto.message}` : ""}
          {s.last_auto.error ? ` · ${s.last_auto.error}` : ""}
        </p>
      )}
      {s?.last_skipped && (
        <p className="muted">Saltada a las {when(s.last_skipped)}: ya había una comprobación en marcha.</p>
      )}
    </details>
  );
}

export function LinksPage() {
  const [state, setState] = useState<State>("broken");
  const url = `/api/links${qs({ state, limit: 500 })}`;
  const page = useApi<Page>(url, [url]);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [chosen, setChosen] = useState<Record<string, boolean>>({});

  const run = async (label: string, call: () => Promise<{ job_id: number }>) => {
    setBusy(true);
    setMsg(label);
    try {
      const r = await call();
      const job = await waitForJob(r.job_id);
      setMsg(job.status === "done" ? job.message : (job.error ?? job.status));
      setChosen({});
      page.reload();
    } catch (e) {
      setMsg(errorText(e));
    } finally {
      setBusy(false);
    }
  };

  const check = () => run("Comprobando enlaces…", () => api.post("/api/links/check"));
  const key = (h: Health) => `${h.run_id}:${h.seq}`;
  const items = page.data?.items ?? [];
  const selected = items.filter((h) => chosen[key(h)] && h.candidate_path);
  const repair = () =>
    run("Reparando…", () =>
      api.post("/api/links/repair", { items: selected.map((h) => ({ run_id: h.run_id, seq: h.seq })) }),
    );

  const counts = page.data?.counts;
  return (
    <section>
      <h1>Salud de enlaces</h1>
      <p className="muted">
        Comprueba que cada enlace creado sigue llegando a su original. Si un original se movió o se renombró
        fuera de nas-sort, se busca en el último escaneo (mismo inodo, o mismo nombre y tamaño) y se propone
        repararlo. Reparar es una ejecución más: queda registrada y se puede deshacer.
      </p>
      <p className="warn">
        Comprobar mira cada original, así que puede despertar los discos del array. Reescanea antes los orígenes
        para que los candidatos estén al día.
      </p>
      <ScheduleBox />
      <div className="row">
        <button type="button" disabled={busy} onClick={() => void check()}>
          Comprobar enlaces
        </button>
        {page.data?.checked_at && (
          <span className="muted">Última comprobación: {page.data.checked_at.slice(0, 16).replace("T", " ")}</span>
        )}
        {msg && <span>{msg}</span>}
      </div>
      {counts && (
        <p role="tablist" aria-label="Estado">
          {(Object.keys(LABEL) as State[]).map((s) => (
            <button
              key={s}
              type="button"
              role="tab"
              aria-selected={state === s}
              className={state === s ? "pill active" : "pill"}
              onClick={() => setState(s)}
              title={HELP[s]}
            >
              {formatCount(counts[s] ?? 0)} {LABEL[s]}
            </button>
          ))}
        </p>
      )}
      <p className="muted">{HELP[state]}</p>
      {page.error && <p className="error">{page.error}</p>}
      {state === "broken" && items.length > 0 && (
        <div className="row">
          <button type="button" disabled={busy || selected.length === 0} onClick={() => void repair()}>
            Reparar {selected.length} seleccionado(s)
          </button>
          <button
            type="button"
            className="link"
            onClick={() => setChosen(Object.fromEntries(items.filter((h) => h.candidate_path).map((h) => [key(h), true])))}
          >
            Seleccionar todos los que tienen candidato
          </button>
        </div>
      )}
      <table>
        <thead>
          <tr>
            {state === "broken" && <th scope="col">Reparar</th>}
            <th scope="col">Enlace</th>
            <th scope="col">Original registrado</th>
            {state === "broken" && <th scope="col">Candidato</th>}
          </tr>
        </thead>
        <tbody>
          {items.map((h) => (
            <tr key={key(h)}>
              {state === "broken" && (
                <td>
                  <input
                    type="checkbox"
                    aria-label={`Reparar ${h.dst_path}`}
                    disabled={!h.candidate_path}
                    checked={!!chosen[key(h)]}
                    onChange={(e) => setChosen({ ...chosen, [key(h)]: e.target.checked })}
                  />
                </td>
              )}
              <td>
                <code>{h.dst_path}</code> <a href={`#/ejecuciones/${h.run_id}`} className="muted">#{h.run_id}</a>
              </td>
              <td className="muted">
                <code>{h.target}</code>
              </td>
              {state === "broken" && (
                <td>{h.candidate_path ? <code>{h.candidate_path}</code> : <span className="muted">sin candidato</span>}</td>
              )}
            </tr>
          ))}
        </tbody>
      </table>
      {page.data && items.length === 0 && <p className="muted">Nada en este estado.</p>}
    </section>
  );
}
