import { useCallback, useEffect, useRef, useState } from "react";
import { api, type Job, type JobEvent } from "./api";

/** Carga datos de la API y permite recargarlos. */
export function useApi<T>(url: string | null, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);
  const reload = useCallback(() => {
    if (!url) return;
    setLoading(true);
    api
      .get<T>(url)
      .then((d) => {
        setData(d);
        setError(null);
      })
      .catch((e: Error) => setError(e.message))
      .finally(() => setLoading(false));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, ...deps]);
  useEffect(reload, [reload]);
  return { data, error, loading, reload, setData };
}

type Listener = (e: JobEvent) => void;
const listeners = new Set<Listener>();
let source: EventSource | null = null;

function ensureSource() {
  if (source) return;
  source = new EventSource("/api/events");
  source.addEventListener("job", (msg) => {
    const ev = JSON.parse((msg as MessageEvent).data) as JobEvent;
    listeners.forEach((l) => l(ev));
  });
  source.onerror = () => {
    // El navegador reintenta solo; no hace falta hacer nada.
  };
}

/** Suscripción a los eventos de trabajos (SSE). */
export function useJobEvents(onEvent: Listener) {
  const ref = useRef(onEvent);
  ref.current = onEvent;
  useEffect(() => {
    ensureSource();
    const l: Listener = (e) => ref.current(e);
    listeners.add(l);
    return () => {
      listeners.delete(l);
    };
  }, []);
}

/** Último estado conocido de los trabajos en curso. */
export function useActiveJobs() {
  const [jobs, setJobs] = useState<Record<number, JobEvent>>({});
  useEffect(() => {
    api
      .get<Job[]>("/api/jobs?limit=500")
      .then((list) => {
        const active: Record<number, JobEvent> = {};
        for (const j of list) {
          if (j.status === "running" || j.status === "queued") {
            active[j.id] = {
              type: "job",
              id: j.id,
              status: j.status,
              progress: j.progress,
              message: j.message,
              kind: j.kind,
            };
          }
        }
        setJobs(active);
      })
      .catch(() => undefined);
  }, []);
  useJobEvents((e) =>
    setJobs((prev) => {
      const next = { ...prev };
      if (e.status === "running" || e.status === "queued") {
        next[e.id] = { ...prev[e.id], ...e, kind: e.kind ?? prev[e.id]?.kind };
      } else {
        delete next[e.id];
      }
      return next;
    }),
  );
  return jobs;
}

/** Espera a que un trabajo termine y devuelve su estado final. */
export function waitForJob(id: number): Promise<Job> {
  return new Promise((resolve) => {
    ensureSource();
    const check = () =>
      api.get<Job>(`/api/jobs/${id}`).then((j) => {
        if (j.status === "done" || j.status === "failed" || j.status === "cancelled") {
          listeners.delete(l);
          resolve(j);
        }
      });
    const l: Listener = (e) => {
      if (e.id === id && e.status !== "running" && e.status !== "queued") void check();
    };
    listeners.add(l);
    void check();
  });
}
