import { useState } from "react";
import { api, formatBytes, formatCount, qs, type Root } from "../api";
import { useApi, waitForJob } from "../hooks";
import { JellyfinBox } from "./Jellyfin";

type DirRow = {
  relpath: string;
  name: string;
  file_count: number;
  video_count: number;
  total_bytes: number;
};
type FileRow = { id: number; relpath: string; name: string; size: number; kind: string };
type Tree = {
  path: string;
  totals: { file_count: number; video_count: number; total_bytes: number };
  dirs: DirRow[];
  files: FileRow[];
  next_dir_cursor: string | null;
  next_file_cursor: string | null;
};
type Scan = {
  id: number;
  status: string;
  started_at: string;
  finished_at: string | null;
  files_seen: number;
  warnings_json: string | null;
};

export function SourcesPage({ args, onChange }: { args: string[]; onChange: () => void }) {
  const roots = useApi<Root[]>("/api/roots");
  const selected = args[0] ? Number(args[0]) : null;
  const path = args.slice(1).join("/");

  return (
    <section>
      <h1>Fuentes</h1>
      <p className="muted">
        Los originales se leen en solo lectura. Escanear recorre carpetas y puede despertar discos
        dormidos del array; para no montar nada, sube un inventario.
      </p>
      {roots.error && <p className="error">{roots.error}</p>}
      <table>
        <thead>
          <tr>
            <th scope="col">Tipo</th>
            <th scope="col">Ruta</th>
            <th scope="col">Origen</th>
            <th scope="col">Acceso</th>
            <th scope="col">Acciones</th>
          </tr>
        </thead>
        <tbody>
          {roots.data?.map((r) => (
            <RootRow key={r.id} root={r} onChange={roots.reload} />
          ))}
        </tbody>
      </table>
      <MountSuggestions
        key={roots.data?.length ?? 0}
        onAdded={() => {
          roots.reload();
          onChange();
        }}
      />
      <AddRoot
        onAdded={() => {
          roots.reload();
          onChange();
        }}
      />
      <InventoryUpload onDone={roots.reload} />
      <JellyfinBox />
      {selected !== null && <Explorer rootId={selected} path={path} />}
    </section>
  );
}

function RootRow({ root, onChange }: { root: Root; onChange: () => void }) {
  const [busy, setBusy] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const scan = async () => {
    setBusy("Escaneando…");
    setError(null);
    try {
      const { job_id } = await api.post<{ job_id: number }>("/api/scans", { root_id: root.id });
      const job = await waitForJob(job_id);
      setBusy(null);
      if (job.status !== "done") setError(job.error ?? job.status);
      onChange();
    } catch (e) {
      setBusy(null);
      setError((e as Error).message);
    }
  };
  const access =
    root.origin === "inventory"
      ? "Inventario (sin montar)"
      : !root.exists
        ? "No existe"
        : root.writable
          ? "Lectura y escritura"
          : "Solo lectura";
  const danger = root.kind === "source" && root.origin === "mount" && root.writable;
  return (
    <tr>
      <td>{root.kind === "source" ? "Originales" : "Librería ordenada"}</td>
      <td>
        <code>{root.path}</code>
      </td>
      <td>{root.origin === "mount" ? "Montaje" : "Inventario"}</td>
      <td className={danger ? "error" : undefined}>
        {access}
        {danger && " — móntalo en ro para poder aplicar"}
      </td>
      <td>
        {root.kind === "source" && (
          <>
            <a href={`#/fuentes/${root.id}`}>Explorar</a>{" "}
            {root.origin === "mount" && (
              <button type="button" onClick={scan} disabled={busy !== null}>
                {busy ?? "Escanear"}
              </button>
            )}
          </>
        )}
        {error && <span className="error"> {error}</span>}
      </td>
    </tr>
  );
}

type Suggestion = {
  path: string;
  fstype: string;
  read_only: boolean;
  kind: "source" | "dest";
  overlaps: string | null;
};

function MountSuggestions({ onAdded }: { onAdded: () => void }) {
  const list = useApi<Suggestion[]>("/api/roots/suggestions");
  if (!list.data?.length) return null;
  return (
    <section className="box" aria-label="Carpetas montadas">
      <h2>Carpetas montadas en el contenedor</h2>
      <p className="muted">
        Las entradas <em>Path</em> de la plantilla que aún no son raíces. Añade las que quieras; nada
        se registra solo.
      </p>
      <table>
        <thead>
          <tr>
            <th scope="col">Ruta</th>
            <th scope="col">Acceso</th>
            <th scope="col">Añadir como</th>
          </tr>
        </thead>
        <tbody>
          {list.data.map((s) => (
            <SuggestionRow key={s.path} s={s} onAdded={onAdded} />
          ))}
        </tbody>
      </table>
    </section>
  );
}

function SuggestionRow({ s, onAdded }: { s: Suggestion; onAdded: () => void }) {
  const [kind, setKind] = useState<"source" | "dest">(s.kind);
  const [error, setError] = useState<string | null>(null);
  const add = async () => {
    setError(null);
    try {
      await api.post("/api/roots", { path: s.path, kind });
      onAdded();
    } catch (err) {
      setError((err as Error).message);
    }
  };
  return (
    <tr>
      <td>
        <code>{s.path}</code>
        {s.overlaps && (
          <span className="muted">
            {" "}
            · se solapa con <code>{s.overlaps}</code>: sus ficheros se escanearían dos veces
          </span>
        )}
      </td>
      <td>{s.read_only ? "Solo lectura" : "Lectura y escritura"}</td>
      <td>
        <select value={kind} onChange={(e) => setKind(e.target.value as "source" | "dest")} aria-label="Tipo">
          <option value="source">Originales</option>
          <option value="dest">Librería ordenada</option>
        </select>{" "}
        <button type="button" onClick={add}>
          Añadir
        </button>
        {error && <span className="error"> {error}</span>}
      </td>
    </tr>
  );
}

function AddRoot({ onAdded }: { onAdded: () => void }) {
  const [path, setPath] = useState("");
  const [kind, setKind] = useState<"source" | "dest">("source");
  const [error, setError] = useState<string | null>(null);
  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setError(null);
    try {
      await api.post("/api/roots", { path, kind });
      setPath("");
      onAdded();
    } catch (err) {
      setError((err as Error).message);
    }
  };
  return (
    <form className="row" onSubmit={submit} aria-label="Añadir raíz">
      <select value={kind} onChange={(e) => setKind(e.target.value as "source" | "dest")}>
        <option value="source">Originales</option>
        <option value="dest">Librería ordenada</option>
      </select>
      <input
        value={path}
        onChange={(e) => setPath(e.target.value)}
        placeholder="/mnt/user/media/anime catala"
        aria-label="Ruta dentro del contenedor"
        required
      />
      <button type="submit">Añadir</button>
      {error && <span className="error">{error}</span>}
    </form>
  );
}

function InventoryUpload({ onDone }: { onDone: () => void }) {
  const [state, setState] = useState<string | null>(null);
  const onFile = async (file: File | undefined) => {
    if (!file) return;
    setState("Subiendo…");
    try {
      const r = await api.upload<{ job_id: number; lines: number; root_path: string }>(
        "/api/inventory",
        file,
      );
      setState(`Importando ${formatCount(r.lines)} líneas en ${r.root_path}…`);
      const job = await waitForJob(r.job_id);
      setState(job.status === "done" ? `Importado: ${job.message ?? ""}` : (job.error ?? job.status));
      onDone();
    } catch (e) {
      setState((e as Error).message);
    }
  };
  return (
    <details className="box">
      <summary>Subir inventario (.tsv)</summary>
      <p className="muted">Genéralo en la terminal de Unraid (solo lee nombres y tamaños):</p>
      <pre>
        {`nice -n 19 ionice -c3 find "/mnt/user/media/anime catala" -type f \\\n  -printf '%s\\t%T@\\t%i\\t%n\\t%p\\n' > /mnt/user/appdata/inventario.tsv`}
      </pre>
      <input type="file" accept=".tsv,.txt" onChange={(e) => onFile(e.target.files?.[0])} />
      {state && <p>{state}</p>}
    </details>
  );
}

function Explorer({ rootId, path }: { rootId: number; path: string }) {
  const [extraFiles, setExtraFiles] = useState<FileRow[]>([]);
  const [cursor, setCursor] = useState<string | null>(null);
  const tree = useApi<Tree>(`/api/roots/${rootId}/tree${qs({ path })}`, [rootId, path]);
  const scans = useApi<Scan[]>(`/api/roots/${rootId}/scans`, [rootId]);
  const parts = path ? path.split("/") : [];
  const more = async () => {
    const next = cursor ?? tree.data?.next_file_cursor;
    if (!next) return;
    const page = await api.get<Tree>(
      `/api/roots/${rootId}/tree${qs({ path, after_file: next })}`,
    );
    setExtraFiles((f) => [...f, ...page.files]);
    setCursor(page.next_file_cursor);
  };
  const last = scans.data?.[0];
  return (
    <section className="box" aria-label="Explorador">
      <nav className="crumbs" aria-label="Ruta">
        <a href={`#/fuentes/${rootId}`}>raíz</a>
        {parts.map((p, i) => (
          <span key={i}>
            {" / "}
            <a href={`#/fuentes/${rootId}/${parts.slice(0, i + 1).map(encodeURIComponent).join("/")}`}>
              {p}
            </a>
          </span>
        ))}
      </nav>
      {last && (
        <p className="muted">
          Último escaneo: {last.status} · {formatCount(last.files_seen)} ficheros ·{" "}
          {last.finished_at ?? last.started_at}
        </p>
      )}
      {tree.error && <p className="error">{tree.error}</p>}
      {tree.data && (
        <>
          <p>
            {formatCount(tree.data.totals.file_count)} ficheros ·{" "}
            {formatCount(tree.data.totals.video_count)} vídeos ·{" "}
            {formatBytes(tree.data.totals.total_bytes)}
          </p>
          <table>
            <thead>
              <tr>
                <th scope="col">Nombre</th>
                <th scope="col">Vídeos</th>
                <th scope="col">Tamaño</th>
              </tr>
            </thead>
            <tbody>
              {tree.data.dirs.map((d) => (
                <tr key={d.relpath}>
                  <td>
                    📁{" "}
                    <a href={`#/fuentes/${rootId}/${d.relpath.split("/").map(encodeURIComponent).join("/")}`}>
                      {d.name}
                    </a>
                  </td>
                  <td>{formatCount(d.video_count)}</td>
                  <td>{formatBytes(d.total_bytes)}</td>
                </tr>
              ))}
              {[...tree.data.files, ...extraFiles].map((f) => (
                <tr key={f.id}>
                  <td>{f.name}</td>
                  <td>{f.kind}</td>
                  <td>{formatBytes(f.size)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          {(cursor ?? tree.data.next_file_cursor) && (
            <button type="button" onClick={more}>
              Cargar más
            </button>
          )}
        </>
      )}
    </section>
  );
}
