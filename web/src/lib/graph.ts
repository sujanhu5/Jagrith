import type { GraphEdge, GraphNode, Report, Route } from "./types";

/** The same shortening for one route: internet > endpoint, without the service in between. */
export const shortPairs = (route: Route) => {
  const steps = route.steps.filter((s, i) => !(s.kind === "service" && route.steps[i + 1]?.kind === "endpoint"
    && route.steps[i + 1]!.node.startsWith(`endpoint:${s.label} `)));
  return steps.slice(1).map((step, i) => `${steps[i]!.node}>${step.node}`);
};

export const pairs = (route: Route) =>
  route.steps.slice(1).map((step, i) => `${route.steps[i]!.node}>${step.node}`);

export const badRoutes = (report: Report) => report.routes ?? [...(report.new_routes ?? []), ...(report.existing_routes ?? [])];

/** The part of the graph worth drawing: every route to money, plus what is open to the internet.
 *  A service and the endpoint it serves are drawn as one box, so the map stays readable. */
export function visible(report: Report): { nodes: GraphNode[]; edges: GraphEdge[] } {
  const keep = new Set(["internet"]);
  const lines = new Set<string>();
  for (const route of [...badRoutes(report), ...report.protected_routes]) {
    route.steps.forEach((s) => keep.add(s.node));
    pairs(route).forEach((p) => lines.add(p));
  }
  for (const edge of report.graph.edges) if (edge.from === "internet") { keep.add(edge.to); lines.add(`internet>${edge.to}`); }
  const used = report.graph.edges.filter((e) => lines.has(`${e.from}>${e.to}`));
  const serves = new Map<string, GraphEdge[]>();
  for (const e of used) if (e.label === "serves") serves.set(e.from, [...(serves.get(e.from) ?? []), e]);
  const seen = new Set<string>();
  const edges: GraphEdge[] = [];
  for (const e of used) {
    if (e.label === "serves") continue;
    for (const to of serves.get(e.to)?.map((s) => s.to) ?? [e.to]) {
      if (!seen.has(`${e.from}>${to}`)) edges.push({ ...e, to });
      seen.add(`${e.from}>${to}`);
    }
  }
  return { nodes: report.graph.nodes.filter((n) => keep.has(n.id) && !serves.has(n.id)), edges };
}

/** Columns by the longest way from the internet, so arrows always point forward. Cycles stop at the node count. */
export function layout(nodes: GraphNode[], edges: GraphEdge[], down: boolean): Map<string, { x: number; y: number }> {
  const depth = new Map(nodes.map((n) => [n.id, 0]));
  for (let round = 0; round < nodes.length; round++) {
    let moved = false;
    for (const e of edges) {
      const next = Math.min(depth.get(e.from)! + 1, nodes.length);
      if (next > depth.get(e.to)!) { depth.set(e.to, next); moved = true; }
    }
    if (!moved) break;
  }
  const columns = new Map<number, GraphNode[]>();
  for (const n of nodes) columns.set(depth.get(n.id)!, [...(columns.get(depth.get(n.id)!) ?? []), n]);
  const place = new Map<string, { x: number; y: number }>();
  [...columns.entries()].sort(([a], [b]) => a - b).forEach(([, column], index) => {
    const before = (n: GraphNode) => {
      const from = edges.filter((e) => e.to === n.id).map((e) => place.get(e.from)).filter((p) => p !== undefined);
      return from.length ? from.reduce((sum, p) => sum + (down ? p.x : p.y), 0) / from.length : 0;
    };
    [...column].sort((a, b) => before(a) - before(b) || a.id.localeCompare(b.id)).forEach((n, row) => {
      const along = index * (down ? 116 : 218);
      const across = (row - (column.length - 1) / 2) * (down ? 196 : 124);
      place.set(n.id, down ? { x: across, y: along } : { x: along, y: across });
    });
  });
  return place;
}

/** Short station names for the home page picture, read from a real route. */
export function stations(route: Route): string[] {
  const names: string[] = [];
  for (const step of route.steps) {
    const service = step.kind === "endpoint" ? step.node.slice("endpoint:".length).split(" ")[0]! : step.label;
    const name = step.kind === "action" ? "Money leaves" : service;
    if (names[names.length - 1] !== name) names.push(name);
  }
  return names;
}
