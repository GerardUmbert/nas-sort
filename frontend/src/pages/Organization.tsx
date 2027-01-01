import { useEffect, useState } from "react";
import { api, formatCount, type Root } from "../api";
import { useApi, waitForJob } from "../hooks";

// Ajustes → Organización: bibliotecas de destino (D-058) y calificación por edades (D-061).

type MediaType = "series" | "movie";
type Resolution = "sd" | "hd" | "4k";

export type LibraryRule = {
  folder: string;
  media_type: MediaType;
  sources: number[];
  resolution: Resolution | null;
  anime: boolean | null;
  variant_tag: string | null;
};

type Libraries = {
  rules: LibraryRule[];
  implicit: { folder: string; media_type: MediaType }[];
  rating_country: string;
  warnings: string[];
};

type PreviewRow = {
  rule: number | null;
  folder: string;
  media_type: MediaType;
  groups: number;
  sample: {
    group_id: number;
    label: string;
    variant: string;
    resolution: Resolution | null;
  }[];
};

type Preview = {
  libraries: PreviewRow[];
  groups: number;
  unknown_resolution: number;
  warnings: string[];
};

const TYPE: Record<MediaType, string> = {
  series: "Series",
  movie: "Películas",
};

const PRESETS: { label: string; rules: LibraryRule[] }[] = [
  {
    label: "Movies 4K aparte",
    rules: [rule("Movies 4K", "movie", { resolution: "4k" })],
  },
  {
    label: "Anime aparte",
    rules: [
      rule("Anime", "series", { anime: true }),
      rule("Anime Movies", "movie", { anime: true }),
    ],
  },
];

// Una regla ya está en la lista si hay otra con la misma carpeta, tipo y condiciones.
function same(a: LibraryRule, b: LibraryRule): boolean {
  return (
    a.folder.trim().toLowerCase() === b.folder.trim().toLowerCase() &&
    a.media_type === b.media_type &&
    a.resolution === b.resolution &&
    a.anime === b.anime
  );
}

function rule(
  folder: string,
  media_type: MediaType,
  extra: Partial<LibraryRule> = {},
): LibraryRule {
  return {
    folder,
    media_type,
    sources: [],
    resolution: null,
    anime: null,
    variant_tag: null,
    ...extra,
  };
}

export function OrganizationSettings() {
  const saved = useApi<Libraries>("/api/libraries");
  const roots = useApi<Root[]>("/api/roots");
  const [rules, setRules] = useState<LibraryRule[]>([]);
  const [country, setCountry] = useState("ES");
  const [preview, setPreview] = useState<Preview | null>(null);
  const [msg, setMsg] = useState<string | null>(null);

  useEffect(() => {
    if (saved.data) {
      setRules(saved.data.rules);
      setCountry(saved.data.rating_country);
    }
  }, [saved.data]);

  // La vista previa se recalcula con las reglas del editor, sin guardarlas.
  useEffect(() => {
    const t = setTimeout(() => {
      api
        .post<Preview>("/api/libraries/preview", { rules })
        .then((p) => {
          setPreview(p);
          setMsg(null);
        })
        .catch((e: Error) => setMsg(e.message));
    }, 300);
    return () => clearTimeout(t);
  }, [rules]);

  const sources = (roots.data ?? []).filter((r) => r.kind === "source");
  const update = (i: number, patch: Partial<LibraryRule>) =>
    setRules(rules.map((r, n) => (n === i ? { ...r, ...patch } : r)));
  const move = (i: number, d: number) => {
    const j = i + d;
    if (j < 0 || j >= rules.length) return;
    const next = [...rules];
    [next[i], next[j]] = [next[j], next[i]];
    setRules(next);
  };

  const save = async () => {
    try {
      const next = await api.put<Libraries>("/api/libraries", {
        rules,
        rating_country: country,
      });
      saved.setData(next);
      setMsg("Guardado. Los planes nuevos usarán estas bibliotecas.");
    } catch (e) {
      setMsg((e as Error).message);
    }
  };

  const classify = async () => {
    setMsg("Descargando géneros y calificaciones…");
    const { job_id } = await api.post<{ job_id: number }>("/api/classify", {});
    const job = await waitForJob(job_id);
    setMsg(job.error ?? job.message ?? "Hecho");
    setRules([...rules]); // recalcula la vista previa
  };

  return (
    <section>
      <h2>Organización</h2>
      <p className="muted">
        Todo va en la raíz de destino. Cada regla manda una parte de las obras a
        una carpeta; gana la primera que encaja, y lo que no encaja con ninguna
        va a <code>Series</code> o <code>Movies</code>. En Jellyfin, crea una
        biblioteca por carpeta, del mismo tipo. Cambiar las reglas no mueve nada
        de lo ya aplicado: se nota en el próximo plan.
      </p>

      <div className="row">
        {PRESETS.map((p) => ({
          ...p,
          missing: p.rules.filter((r) => !rules.some((x) => same(x, r))),
        }))
          .filter((p) => p.missing.length > 0) // lo que ya está en la lista no se ofrece otra vez
          .map((p) => (
            <button
              key={p.label}
              type="button"
              onClick={() => setRules([...rules, ...p.missing])}
            >
              + {p.label}
            </button>
          ))}
        <button
          type="button"
          onClick={() => setRules([...rules, rule("", "series")])}
        >
          + Regla vacía
        </button>
      </div>

      {rules.length > 0 && (
        <table>
          <thead>
            <tr>
              <th>#</th>
              <th>Carpeta</th>
              <th>Tipo</th>
              <th>Resolución</th>
              <th>Anime</th>
              <th>Origen</th>
              <th>Etiqueta de variante</th>
              <th />
            </tr>
          </thead>
          <tbody>
            {rules.map((r, i) => (
              <tr key={i}>
                <td>{i + 1}</td>
                <td>
                  <input
                    value={r.folder}
                    placeholder="Movies 4K"
                    onChange={(e) => update(i, { folder: e.target.value })}
                  />
                </td>
                <td>
                  <select
                    value={r.media_type}
                    onChange={(e) =>
                      update(i, { media_type: e.target.value as MediaType })
                    }
                  >
                    <option value="series">Series</option>
                    <option value="movie">Películas</option>
                  </select>
                </td>
                <td>
                  <select
                    value={r.resolution ?? ""}
                    onChange={(e) =>
                      update(i, {
                        resolution: (e.target.value ||
                          null) as Resolution | null,
                      })
                    }
                  >
                    <option value="">cualquiera</option>
                    <option value="sd">SD (menos de 720)</option>
                    <option value="hd">HD (720–1080)</option>
                    <option value="4k">4K (1440 o más)</option>
                  </select>
                </td>
                <td>
                  <select
                    value={r.anime === null ? "" : String(r.anime)}
                    onChange={(e) =>
                      update(i, {
                        anime:
                          e.target.value === ""
                            ? null
                            : e.target.value === "true",
                      })
                    }
                  >
                    <option value="">da igual</option>
                    <option value="true">sí</option>
                    <option value="false">no</option>
                  </select>
                </td>
                <td>
                  {sources.length === 0 ? (
                    <span className="muted">sin orígenes</span>
                  ) : (
                    <div className="checks-inline">
                      {sources.map((s) => (
                        <label key={s.id} title={s.path}>
                          <input
                            type="checkbox"
                            checked={r.sources.includes(s.id)}
                            onChange={(e) =>
                              update(i, {
                                sources: e.target.checked
                                  ? [...r.sources, s.id]
                                  : r.sources.filter((x) => x !== s.id),
                              })
                            }
                          />
                          {s.path}
                        </label>
                      ))}
                      {r.sources.length === 0 && (
                        <span className="muted">(cualquiera)</span>
                      )}
                    </div>
                  )}
                </td>
                <td>
                  <input
                    value={r.variant_tag ?? ""}
                    placeholder="p. ej. ca"
                    onChange={(e) =>
                      update(i, { variant_tag: e.target.value || null })
                    }
                  />
                </td>
                <td>
                  <button
                    type="button"
                    onClick={() => move(i, -1)}
                    title="Subir"
                  >
                    ↑
                  </button>
                  <button
                    type="button"
                    onClick={() => move(i, 1)}
                    title="Bajar"
                  >
                    ↓
                  </button>
                  <button
                    type="button"
                    onClick={() => setRules(rules.filter((_, n) => n !== i))}
                  >
                    Quitar
                  </button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}

      <label className="form">
        <span>
          País de la calificación por edades del NFO (si no tiene, se usa la de
          EE. UU.; sin ninguna, no se escribe). El control parental lo hace
          Jellyfin en cada usuario.
        </span>
        <input
          value={country}
          maxLength={2}
          onChange={(e) => setCountry(e.target.value.toUpperCase())}
        />
      </label>

      <div className="row">
        <button type="button" onClick={save}>
          Guardar organización
        </button>
        <button
          type="button"
          onClick={classify}
          title="Necesario para las reglas de anime y para la calificación"
        >
          Descargar géneros y calificaciones de lo ya identificado
        </button>
      </div>
      {msg && <p>{msg}</p>}
      {(preview?.warnings ?? []).map((w) => (
        <p key={w} className="warn">
          {w}
        </p>
      ))}

      {preview && (
        <>
          <h3>Vista previa</h3>
          <p className="muted">
            {formatCount(preview.groups)} grupos identificados
            {preview.unknown_resolution > 0 &&
              ` · ${formatCount(preview.unknown_resolution)} sin resolución conocida (analiza la calidad o` +
                " revisa las etiquetas: no encajan con las reglas de resolución)"}
          </p>
          <table>
            <thead>
              <tr>
                <th>Carpeta</th>
                <th>Tipo</th>
                <th>Grupos</th>
                <th>Ejemplos</th>
              </tr>
            </thead>
            <tbody>
              {preview.libraries.map((row) => (
                <tr key={`${row.rule ?? row.media_type}-${row.folder}`}>
                  <td>
                    <code>{row.folder}/</code>
                    {row.rule === null && (
                      <span className="muted"> (final)</span>
                    )}
                  </td>
                  <td>{TYPE[row.media_type]}</td>
                  <td>{formatCount(row.groups)}</td>
                  <td className="muted">
                    {row.sample
                      .slice(0, 5)
                      .map((s) =>
                        s.variant ? `${s.label} [${s.variant}]` : s.label,
                      )
                      .join(" · ")}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </>
      )}
    </section>
  );
}
