import { useEffect, useState } from "react";

type Root = {
  path: string;
  kind: "source" | "dest";
  exists: boolean;
  writable: boolean;
  dev: number | null;
};

type Status = {
  version: string;
  mode: "readonly" | "write";
  can_apply: boolean;
  roots: Root[];
  warnings: string[];
};

export function App() {
  const [status, setStatus] = useState<Status | null>(null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/status")
      .then((r) => (r.ok ? r.json() : Promise.reject(new Error(`HTTP ${r.status}`))))
      .then(setStatus)
      .catch((e: Error) => setError(e.message));
  }, []);

  return (
    <main>
      <header>
        <h1>nas-sort</h1>
        {status && (
          <span className={`mode mode-${status.mode}`}>
            {status.mode === "readonly" ? "Solo lectura" : "Escritura"}
          </span>
        )}
      </header>

      {error && <p className="error">No se pudo leer el estado: {error}</p>}
      {!status && !error && <p>Cargando…</p>}

      {status && (
        <>
          {status.warnings.length > 0 && (
            <section className="warnings" aria-label="Avisos">
              {status.warnings.map((w) => (
                <p key={w}>{w}</p>
              ))}
            </section>
          )}

          <section>
            <h2>Raíces</h2>
            <table>
              <thead>
                <tr>
                  <th scope="col">Tipo</th>
                  <th scope="col">Ruta</th>
                  <th scope="col">Acceso</th>
                </tr>
              </thead>
              <tbody>
                {status.roots.map((r) => (
                  <tr key={r.kind + r.path}>
                    <td>{r.kind === "source" ? "Originales" : "Librería ordenada"}</td>
                    <td>
                      <code>{r.path}</code>
                    </td>
                    <td>
                      {!r.exists
                        ? "No existe"
                        : r.writable
                          ? "Lectura y escritura"
                          : "Solo lectura"}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </section>

          <p className="muted">
            Versión {status.version} ·{" "}
            {status.can_apply ? "Se pueden aplicar planes" : "Aplicar planes está desactivado"}
          </p>
        </>
      )}
    </main>
  );
}
