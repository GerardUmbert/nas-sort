import { useState } from "react";
import { api, formatCount } from "../api";
import { useApi, waitForJob } from "../hooks";

type JellyfinStatus = {
  configured: boolean;
  counts: { origin: string; type: string; n: number; at: string; with_path: number }[];
};

// Se pega en la consola del navegador (F12) con la web de Jellyfin abierta y la sesión iniciada.
// Solo lee con la sesión del propio usuario; descarga jellyfin-items.json.
export const CONSOLE_SNIPPET = `(async () => {
  const c = window.ApiClient, base = c.serverAddress(), token = c.accessToken();
  const user = c.getCurrentUserId(), items = [];
  for (let start = 0; ; start += 500) {
    const url = base + "/Items?userId=" + user + "&recursive=true"
      + "&includeItemTypes=Series,Movie,Episode&fields=Path,ProviderIds,OriginalTitle"
      + "&enableImages=false&startIndex=" + start + "&limit=500";
    const r = await fetch(url, { headers: { Authorization: 'MediaBrowser Token="' + token + '"' } });
    const page = await r.json();
    items.push(...page.Items);
    if (start + 500 >= page.TotalRecordCount) break;
  }
  const a = document.createElement("a");
  a.href = URL.createObjectURL(new Blob([JSON.stringify({ Items: items })]));
  a.download = "jellyfin-items.json";
  a.click();
  console.log(items.length + " elementos");
})();`;

export function JellyfinBox() {
  const status = useApi<JellyfinStatus>("/api/jellyfin");
  const [msg, setMsg] = useState<string | null>(null);

  const finish = async (jobId: number) => {
    const job = await waitForJob(jobId);
    setMsg(job.status === "done" ? `Guardado: ${job.message ?? ""}` : (job.error ?? job.status));
    status.reload();
  };

  const onFile = async (file: File | undefined) => {
    if (!file) return;
    setMsg("Subiendo…");
    try {
      const r = await api.upload<{ job_id: number; items: number; with_path: number }>(
        "/api/jellyfin/import",
        file,
      );
      setMsg(`Importando ${formatCount(r.items)} elementos (${formatCount(r.with_path)} con ruta)…`);
      await finish(r.job_id);
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  const sync = async () => {
    setMsg("Consultando Jellyfin…");
    try {
      const r = await api.post<{ job_id: number }>("/api/jellyfin/sync");
      await finish(r.job_id);
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  return (
    <details className="box">
      <summary>Pistas de Jellyfin (solo lectura)</summary>
      <p className="muted">
        Lo que Jellyfin ya sabe se usa como pista, nunca como verdad: cada ID pasa por la misma
        puntuación que el resto. No hace falta ser administrador.
      </p>
      <ol>
        <li>Abre la web de Jellyfin con tu usuario.</li>
        <li>
          Abre la consola del navegador (F12 → Consola), pega esto y pulsa Intro. Descarga{" "}
          <code>jellyfin-items.json</code>:
        </li>
      </ol>
      <pre>{CONSOLE_SNIPPET}</pre>
      <p>
        <label>
          Subir <code>jellyfin-items.json</code>:{" "}
          <input type="file" accept=".json" onChange={(e) => onFile(e.target.files?.[0])} />
        </label>
      </p>
      <p>
        <button type="button" disabled={!status.data?.configured} onClick={() => void sync()}>
          Consultar Jellyfin directamente
        </button>{" "}
        <span className="muted">
          {status.data?.configured
            ? "con la URL y el token de Ajustes"
            : "configura la URL y el token en Ajustes"}
        </span>
      </p>
      {status.data && status.data.counts.length > 0 && (
        <table>
          <thead>
            <tr>
              <th scope="col">Origen</th>
              <th scope="col">Tipo</th>
              <th scope="col">Elementos</th>
              <th scope="col">Con ruta</th>
              <th scope="col">Fecha</th>
            </tr>
          </thead>
          <tbody>
            {status.data.counts.map((c) => (
              <tr key={`${c.origin}-${c.type}`}>
                <td>{c.origin === "import" ? "JSON subido" : "Consulta directa"}</td>
                <td>{c.type}</td>
                <td>{formatCount(c.n)}</td>
                <td>{formatCount(c.with_path)}</td>
                <td>{c.at.slice(0, 16).replace("T", " ")}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {msg && <p>{msg}</p>}
    </details>
  );
}
