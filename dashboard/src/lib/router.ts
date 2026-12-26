/**
 * Hash routing, hand rolled: eight screens and a side panel do not need a
 * router dependency, but a refresh should keep you where you were.
 *
 *   #/matches        a screen
 *   #/matches/1420   the same screen with that job open
 */
import { useCallback, useEffect, useState } from "react";

export const VIEWS = [
  "today",
  "matches",
  "applications",
  "replies",
  "answers",
  "autopilot",
  "credit",
  "settings",
] as const;
export type View = (typeof VIEWS)[number];

export interface Route {
  view: View;
  jobId: number | null;
}

/** Links saved before the screens were renamed still work. */
const OLD: Record<string, View> = { overview: "today", jobs: "matches" };

function parse(hash: string): Route {
  const [name = "", id = ""] = hash.replace(/^#\/?/, "").split("/");
  const view = OLD[name] ?? (VIEWS.find((known) => known === name) || "today");
  return { view, jobId: /^\d+$/.test(id) ? Number(id) : null };
}

export const href = (view: View, jobId?: number | null) =>
  `#/${view}${jobId ? `/${jobId}` : ""}`;

export function useRoute(): [Route, (view: View, jobId?: number | null) => void] {
  const [route, setRoute] = useState<Route>(() => parse(window.location.hash));

  useEffect(() => {
    const onChange = () => setRoute(parse(window.location.hash));
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);

  const go = useCallback((view: View, jobId?: number | null) => {
    window.location.hash = href(view, jobId);
  }, []);
  return [route, go];
}

export function useWide(query = "(min-width: 1061px)"): boolean {
  const [wide, setWide] = useState(() => window.matchMedia(query).matches);
  useEffect(() => {
    const media = window.matchMedia(query);
    const onChange = () => setWide(media.matches);
    media.addEventListener("change", onChange);
    return () => media.removeEventListener("change", onChange);
  }, [query]);
  return wide;
}
