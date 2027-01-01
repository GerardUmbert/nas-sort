import { useState } from "react";
import { api, formatBytes, formatCount } from "../api";
import { useApi, waitForJob } from "../hooks";

type Quality = {
  width: number | null;
  height: number | null;
  label: string | null;
  codec: string | null;
  bitrate: number | null;
  duration: number | null;
  audio: { lang: string | null; codec: string | null; channels: number | null }[];
  subs: { lang: string | null }[];
  error: string | null;
};

type Cell = { file_id: number; relpath: string; size: number; quality: Quality | null };

type Versions = {
  columns: { id: number; label: string; variant_label: string }[];
  rows: { season: number; episode: number; episode_end: number | null; cells: Record<string, Cell[]>; best: number | null }[];
  summary: Record<
    string,
    { files: number; probed: number; labels: Record<string, number>; audio: string[]; subs: string[]; only_here: number }
  >;
};

function code(r: Versions["rows"][number]): string {
  const s = `S${String(r.season).padStart(2, "0")}E${String(r.episode).padStart(2, "0")}`;
  return r.episode_end && r.episode_end > r.episode ? `${s}-E${String(r.episode_end).padStart(2, "0")}` : s;
}

function describe(q: Quality | null): string {
  if (!q) return "sin analizar";
  if (q.error) return `error: ${q.error}`;
  const parts = [q.label, q.codec, q.bitrate ? `${(q.bitrate / 1e6).toFixed(1)} Mb/s` : null];
  const langs = q.audio.map((a) => a.lang ?? "?").join("+");
  if (langs) parts.push(`audio ${langs}`);
  return parts.filter(Boolean).join(" · ");
}

export function VersionsPanel({ groupId }: { groupId: number }) {
  const v = useApi<Versions>(`/api/groups/${groupId}/versions`, [groupId]);
  const [msg, setMsg] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [all, setAll] = useState(false);

  const probe = async () => {
    setBusy(true);
    setMsg("Analizando con ffprobe…");
    try {
      const r = await api.post<{ job_id: number }>("/api/quality/probe", { group_id: groupId });
      const job = await waitForJob(r.job_id);
      setMsg(job.status === "done" ? job.message : (job.error ?? job.status));
      v.reload();
    } catch (e) {
      setMsg((e as Error).message);
    } finally {
      setBusy(false);
    }
  };

  if (v.error) return <p className="error">{v.error}</p>;
  if (!v.data) return null;
  const d = v.data;
  const rows = all ? d.rows : d.rows.slice(0, 60);

  return (
    <div className="box">
      <h2>Versiones y calidad</h2>
      <p className="muted">
        Compara las variantes de esta obra episodio a episodio. El análisis usa ffprobe: solo lee la cabecera de cada
        vídeo, pero despierta los discos donde estén. No se repite si los ficheros no han cambiado.
      </p>
      <div className="row">
        <button type="button" disabled={busy} onClick={() => void probe()}>
          Analizar calidad
        </button>
        {msg && <span>{msg}</span>}
      </div>
      <table>
        <thead>
          <tr>
            <th scope="col">Variante</th>
            <th scope="col">Vídeos</th>
            <th scope="col">Calidad</th>
            <th scope="col">Audio</th>
            <th scope="col">Subtítulos internos</th>
            <th scope="col">Solo en esta</th>
          </tr>
        </thead>
        <tbody>
          {d.columns.map((c) => {
            const s = d.summary[String(c.id)];
            return (
              <tr key={c.id}>
                <td>
                  <a href={`#/series/${c.id}`}>{c.variant_label || c.label}</a>
                </td>
                <td>
                  {formatCount(s.files)} <span className="muted">({formatCount(s.probed)} analizados)</span>
                </td>
                <td>
                  {Object.entries(s.labels)
                    .map(([k, n]) => `${k} ×${n}`)
                    .join(", ") || "—"}
                </td>
                <td>{s.audio.join(", ") || "—"}</td>
                <td>{s.subs.join(", ") || "—"}</td>
                <td>{formatCount(s.only_here)}</td>
              </tr>
            );
          })}
        </tbody>
      </table>
      {d.columns.length > 1 && (
        <>
          <h3>Por episodio</h3>
          <table>
            <thead>
              <tr>
                <th scope="col">Episodio</th>
                {d.columns.map((c) => (
                  <th key={c.id} scope="col">
                    {c.variant_label || c.label}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {rows.map((r) => (
                <tr key={code(r)}>
                  <td>{code(r)}</td>
                  {d.columns.map((c) => {
                    const cells = r.cells[String(c.id)] ?? [];
                    if (!cells.length) return <td key={c.id} className="muted">falta</td>;
                    return (
                      <td key={c.id}>
                        {cells.map((x) => (
                          <div key={x.file_id} title={x.relpath}>
                            {r.best === x.file_id && <strong>★ </strong>}
                            {describe(x.quality)} <span className="muted">{formatBytes(x.size)}</span>
                          </div>
                        ))}
                      </td>
                    );
                  })}
                </tr>
              ))}
            </tbody>
          </table>
          {!all && d.rows.length > rows.length && (
            <button type="button" onClick={() => setAll(true)}>
              Ver los {formatCount(d.rows.length)} episodios
            </button>
          )}
          <p className="muted">★ = mejor versión (más resolución y, a igual resolución, más tasa de bits).</p>
        </>
      )}
    </div>
  );
}
