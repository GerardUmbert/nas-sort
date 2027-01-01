import { useEffect, useState } from "react";
import type { Status } from "./api";
import { useActiveJobs, useApi } from "./hooks";
import { SourcesPage } from "./pages/Sources";
import { LinksPage } from "./pages/Links";
import { PlanPage } from "./pages/Plan";
import { RunsPage } from "./pages/Runs";
import { ReorganizePage } from "./pages/Reorganize";
import { ProposalsPage } from "./pages/Proposals";
import { SeriesPage } from "./pages/Series";
import { SettingsPage } from "./pages/Settings";

type Route = { id: string; label: string; ready: boolean };

export const ROUTES: Route[] = [
  { id: "fuentes", label: "Fuentes", ready: true },
  { id: "series", label: "Series", ready: true },
  { id: "propuestas", label: "Propuestas", ready: true },
  { id: "plan", label: "Plan", ready: true },
  { id: "ejecuciones", label: "Ejecuciones", ready: true },
  { id: "enlaces", label: "Salud de enlaces", ready: true },
  { id: "reorganizar", label: "Reorganizar originales", ready: true },
  { id: "ajustes", label: "Ajustes", ready: true },
];

const MODE_LABEL: Record<string, string> = {
  readonly: "Solo lectura",
  write: "Escritura",
  reorganize: "Reorganizar originales",
};

export function useHashRoute(): [string, string[]] {
  const read = () => {
    const parts = window.location.hash.replace(/^#\/?/, "").split("/").filter(Boolean);
    return parts.length ? parts : ["fuentes"];
  };
  const [parts, setParts] = useState(read);
  useEffect(() => {
    const on = () => setParts(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return [parts[0], parts.slice(1).map(decodeURIComponent)];
}

export function App() {
  const [route, args] = useHashRoute();
  const status = useApi<Status>("/api/status");
  const jobs = useActiveJobs();
  const active = Object.values(jobs);

  return (
    <div className="layout">
      <nav className="sidebar" aria-label="Secciones">
        <div className="brand">nas-sort</div>
        <ul>
          {ROUTES.map((r) => (
            <li key={r.id}>
              <a href={`#/${r.id}`} aria-current={route === r.id ? "page" : undefined}>
                {r.label}
              </a>
            </li>
          ))}
        </ul>
        {status.data && <div className="version">v{status.data.version}</div>}
      </nav>
      <div className="content">
        <header className="topbar">
          {status.data && (
            <span className={`pill mode-${status.data.mode}`}>
              {MODE_LABEL[status.data.mode] ?? status.data.mode}
            </span>
          )}
          {status.data && !status.data.can_apply && status.data.mode !== "readonly" && (
            <span className="pill warn">Aplicar bloqueado</span>
          )}
          <span className="spacer" />
          {active.map((j) => (
            <span key={j.id} className="job" title={j.message ?? ""}>
              {j.kind ?? "trabajo"} #{j.id}{" "}
              {j.status === "queued" ? "en cola" : `${Math.round((j.progress ?? 0) * 100)} %`}
            </span>
          ))}
        </header>
        {status.data && status.data.warnings.length > 0 && (
          <section className="warnings" aria-label="Avisos">
            {status.data.warnings.map((w) => (
              <p key={w}>{w}</p>
            ))}
          </section>
        )}
        <main>
          <Page route={route} args={args} onChange={status.reload} />
        </main>
      </div>
    </div>
  );
}

function Page({ route, args, onChange }: { route: string; args: string[]; onChange: () => void }) {
  switch (route) {
    case "fuentes":
      return <SourcesPage args={args} onChange={onChange} />;
    case "series":
      return <SeriesPage args={args} />;
    case "propuestas":
      return <ProposalsPage />;
    case "plan":
      return <PlanPage args={args} />;
    case "ejecuciones":
      return <RunsPage args={args} />;
    case "enlaces":
      return <LinksPage />;
    case "reorganizar":
      return <ReorganizePage args={args} />;
    case "ajustes":
      return <SettingsPage />;
    default: {
      const r = ROUTES.find((x) => x.id === route);
      return (
        <section>
          <h1>{r?.label ?? "No encontrado"}</h1>
          <p className="muted">Esta sección llega en una fase posterior.</p>
        </section>
      );
    }
  }
}
