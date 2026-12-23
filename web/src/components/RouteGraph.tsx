import { Background, BackgroundVariant, Controls, Handle, MarkerType, Position, ReactFlow, type Edge, type Node, type NodeProps } from "@xyflow/react";
import { useMemo } from "react";
import { badRoutes, layout, shortPairs, visible } from "../lib/graph";
import type { Report } from "../lib/types";
import { useWide } from "./useWide";

type Data = { label: string; kind: string; service: string; tone: "bad" | "unsure" | "good" | "plain"; down: boolean };
const TONE = {
  bad: "border-stop-bright bg-stop text-white", unsure: "border-gold bg-gold text-ink",
  good: "border-go-bright bg-ink-2 text-white", plain: "border-ink-line bg-ink text-mist",
};
const KIND: Record<string, string> = { internet: "outside", agent: "reads what strangers write", service: "service", endpoint: "endpoint", action: "payout" };

function Station({ data }: NodeProps<Node<Data>>) {
  return (
    <div className={`w-[172px] rounded-xl border-2 px-3.5 py-2.5 text-left leading-tight ${TONE[data.tone]}`}>
      <Handle type="target" position={data.down ? Position.Top : Position.Left} />
      <span className="block text-[15px] font-semibold">{data.kind === "endpoint" ? data.service : data.label}</span>
      <span className={`block break-words ${data.kind === "endpoint" ? "code text-[12px]" : "text-[13px]"}`}>{data.kind === "endpoint" ? data.label : KIND[data.kind]}</span>
      <Handle type="source" position={data.down ? Position.Bottom : Position.Right} />
    </div>
  );
}
const nodeTypes = { station: Station };

export function RouteGraph({ report }: { report: Report }) {
  const wide = useWide(768);
  const { nodes, edges } = useMemo(() => {
    const seen = visible(report);
    const place = layout(seen.nodes, seen.edges, !wide);
    const tone = new Map<string, Data["tone"]>();
    const lines = new Map<string, Data["tone"]>();
    const paint = (routes: typeof report.protected_routes, value: Data["tone"]) => routes.forEach((r) => {
      r.steps.forEach((s) => tone.set(s.node, value));
      shortPairs(r).forEach((p) => lines.set(p, value));
    });
    paint(report.protected_routes, "good");
    paint(badRoutes(report).filter((r) => r.status === "UNKNOWN"), "unsure");
    paint(badRoutes(report).filter((r) => r.status === "UNSAFE"), "bad");
    const color = { bad: "#ff7a66", unsure: "#ffb31a", good: "#6fd6b0", plain: "#6b867e" };
    return {
      nodes: seen.nodes.map((n): Node<Data> => ({
        id: n.id, type: "station", position: place.get(n.id)!,
        data: { label: n.label.replace(" (money leaves)", "").replace(/^TOOL /, "tool "), kind: n.kind, service: n.service, tone: tone.get(n.id) ?? "plain", down: !wide },
      })),
      edges: seen.edges.map((e): Edge & { pathOptions: { stepPosition: number } } => {
        const [a, b] = [place.get(e.from)!, place.get(e.to)!];
        const long = wide ? b.x - a.x > 300 : b.y - a.y > 200; // passes a column: turn just before the end
        const t = lines.get(`${e.from}>${e.to}`) ?? "plain";
        return {
          id: `${e.from}>${e.to}`, source: e.from, target: e.to, type: "smoothstep", pathOptions: { stepPosition: long ? 0.93 : 0.5 }, animated: t === "bad",
          style: { stroke: color[t], strokeWidth: t === "plain" ? 1.5 : 3 }, zIndex: t === "bad" ? 2 : 0,
          markerEnd: { type: MarkerType.ArrowClosed, color: color[t] },
        };
      }),
    };
  }, [report, wide]);
  return (
    <div className="on-ink h-[520px] stage overflow-hidden rounded-3xl! md:h-[380px]" role="group" aria-label="Map of routes. The same route is written out as a list below.">
      <ReactFlow key={`${wide}-${nodes.length}-${report.result}`} nodes={nodes} edges={edges} nodeTypes={nodeTypes} fitView
        fitViewOptions={{ padding: wide ? "36px" : "20px" }} minZoom={0.25} maxZoom={1.6} nodesDraggable={false} nodesConnectable={false} nodesFocusable={false}
        edgesFocusable={false} elementsSelectable={false} zoomOnScroll={false} preventScrolling={false} panOnDrag={wide}>
        <Background variant={BackgroundVariant.Dots} gap={22} size={1} color="#35524b" />
        <Controls showInteractive={false} />
      </ReactFlow>
    </div>
  );
}
