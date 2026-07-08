export type Lens = "traces" | "profiler" | "experiments" | "health" | "live";

export interface RouteState {
  project: string;
  traceId: string | null;
  lens: Lens;
  spanId: string | null;
  searchQuery: string | null;
}

export const DEFAULT_PROJECT = "proj-1";

export function parseRouteUrl(href: string): RouteState {
  const url = new URL(href);
  const parts = url.pathname.split("/").filter(Boolean);
  const project = parts[0] === "p" && parts[1] ? parts[1] : DEFAULT_PROJECT;
  const lensSegment = parts[0] === "p" ? parts[2] : parts[0];
  const traceSegment = parts[0] === "p" ? parts[3] : parts[1];
  const profileSegment = parts[0] === "p" ? parts[4] : parts[2];
  const lens =
    lensSegment === "live"
      ? "live"
      : lensSegment === "experiments"
        ? "experiments"
        : lensSegment === "health"
          ? "health"
          : lensSegment === "traces" && profileSegment === "profile"
            ? "profiler"
            : "traces";
  const traceId =
    (lensSegment === "traces" || lensSegment === "experiments") && traceSegment
      ? traceSegment
      : lens === "health"
        ? url.searchParams.get("trace")
      : null;
  return {
    project,
    traceId,
    lens,
    spanId: url.searchParams.get("span"),
    searchQuery: url.searchParams.get("q"),
  };
}

export function routeHref(route: RouteState): string {
  const path =
    route.lens === "live"
      ? `/p/${route.project}/live`
      : route.lens === "health"
        ? `/p/${route.project}/health`
      : route.lens === "experiments"
        ? `/p/${route.project}/experiments${route.traceId ? `/${route.traceId}` : ""}`
        : route.lens === "profiler" && route.traceId
          ? `/p/${route.project}/traces/${route.traceId}/profile`
          : route.traceId
            ? `/p/${route.project}/traces/${route.traceId}`
            : `/p/${route.project}/traces`;
  const params = new URLSearchParams();
  if (route.lens === "health" && route.traceId) params.set("trace", route.traceId);
  if (route.spanId) params.set("span", route.spanId);
  if (route.searchQuery) params.set("q", route.searchQuery);
  return `${path}${params.size ? `?${params.toString()}` : ""}`;
}
