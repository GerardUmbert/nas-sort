import { useState } from "react";
import { api } from "../api";
import { useApi } from "../hooks";
import { OrganizationSettings } from "./Organization";

type Secret = { set: boolean };
type Settings = Record<string, string | number | boolean | Secret | unknown[]>;

// Se editan en la sección Organización.
const OWN_SECTION = new Set(["libraries", "rating_country"]);

const LABELS: Record<string, string> = {
  scan_pause_ms: "Pausa entre carpetas al escanear (ms)",
  metadata_languages: "Idiomas de búsqueda de metadatos",
  metadata_rate_per_s: "Peticiones por segundo a cada proveedor",
  identify_threshold: "Confianza mínima para identificar solo (%)",
  tmdb_api_key: "Clave de TMDB",
  tvdb_api_key: "Clave de TheTVDB",
  tvdb_pin: "PIN de suscriptor de TheTVDB (opcional)",
  jellyfin_url: "URL de Jellyfin (solo lectura)",
  jellyfin_api_key: "Token de Jellyfin (clave de API o token de sesión de un usuario)",
  mcp_token: "Token del servidor MCP en /mcp (vacío = apagado; sin más permisos, el agente solo lee y propone)",
  mcp_allow_jobs: "Permitir al agente lanzar análisis y decidir propuestas",
  mcp_allow_apply: "Permitir al agente aplicar, deshacer y reparar (necesita el modo escritura)",
  mcp_allow_reorganize:
    "Permitir al agente mover los ficheros originales y deshacerlo (necesita el modo reorganize)",
  apply_pause_ms: "Pausa entre operaciones al aplicar (ms)",
  link_check_auto: "Comprobar los enlaces automáticamente (despierta los discos; ver Salud de enlaces)",
  link_check_cron: "Cuándo comprobar los enlaces (cron de 5 campos, hora del contenedor)",
};

function isSecret(v: unknown): v is Secret {
  return typeof v === "object" && v !== null && "set" in v;
}

export function SettingsPage() {
  const settings = useApi<Settings>("/api/settings");
  const [draft, setDraft] = useState<Record<string, string>>({});
  const [msg, setMsg] = useState<string | null>(null);

  const save = async (e: React.FormEvent) => {
    e.preventDefault();
    const body: Record<string, string> = {};
    for (const [k, v] of Object.entries(draft)) if (v !== "") body[k] = v;
    try {
      const next = await api.put<Settings>("/api/settings", body);
      settings.setData(next);
      setDraft({});
      setMsg("Guardado");
    } catch (err) {
      setMsg((err as Error).message);
    }
  };

  return (
    <section>
      <h1>Ajustes</h1>
      <p className="muted">Las claves se guardan en /config y nunca se muestran ni se exportan.</p>
      {settings.data && (
        <form onSubmit={save} className="form">
          {Object.entries(settings.data)
            .filter(([key]) => !OWN_SECTION.has(key))
            .map(([key, value]) => (
            <label key={key}>
              <span>{LABELS[key] ?? key}</span>
              {typeof value === "boolean" ? (
                <input
                  type="checkbox"
                  checked={draft[key] !== undefined ? draft[key] === "true" : value}
                  onChange={(e) => setDraft({ ...draft, [key]: String(e.target.checked) })}
                />
              ) : isSecret(value) ? (
                <input
                  type="password"
                  autoComplete="off"
                  placeholder={value.set ? "•••••• (guardada)" : "sin configurar"}
                  value={draft[key] ?? ""}
                  onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
                />
              ) : (
                <input
                  value={draft[key] ?? String(value)}
                  onChange={(e) => setDraft({ ...draft, [key]: e.target.value })}
                />
              )}
            </label>
          ))}
          <button type="submit">Guardar</button>
          {msg && <span> {msg}</span>}
        </form>
      )}
      <OrganizationSettings />
    </section>
  );
}
