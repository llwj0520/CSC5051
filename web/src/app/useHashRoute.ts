// Tiny hash router: #/chat/:sid · #/exp · #/exp/:name · #/exp/:name/run/:runId?vs=:runId2
import { useEffect, useState } from "react";

export type Route = { parts: string[]; query: URLSearchParams };

function read(): Route {
  const raw = window.location.hash.replace(/^#\/?/, "");
  const [path, qs] = raw.split("?");
  return { parts: path.split("/").filter(Boolean).map(decodeURIComponent), query: new URLSearchParams(qs ?? "") };
}

export function useHashRoute(): Route {
  const [route, setRoute] = useState<Route>(read);
  useEffect(() => {
    const on = () => setRoute(read());
    window.addEventListener("hashchange", on);
    return () => window.removeEventListener("hashchange", on);
  }, []);
  return route;
}

export function go(path: string, query?: Record<string, string | undefined | null>) {
  const q = new URLSearchParams();
  for (const [k, v] of Object.entries(query ?? {})) if (v) q.set(k, v);
  const s = q.toString();
  window.location.hash = "/" + path.replace(/^\//, "") + (s ? `?${s}` : "");
}

export const href = (path: string) => "#/" + path.replace(/^\//, "");
