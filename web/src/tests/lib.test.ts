import { describe, expect, it } from "vitest";
import { percent, rupees, toPaise } from "../lib/format";
import { layout, shortPairs, stations, visible } from "../lib/graph";
import { unsafeReport } from "./data";

describe("money", () => {
  it.each([["2,500", 250_000], ["2500.5", 250_050], ["0.29", 29], ["1,00,000.01", 10_000_001], ["₹ 19.99", 1999]])(
    "reads %s exactly", (text, paise) => expect(toPaise(text)).toBe(paise));
  it.each(["", "0", "-5", "1.234", "abc", "1e5", "."])("refuses %j", (text) => expect(toPaise(text)).toBeNull());
  it("writes Indian groups", () => {
    expect(rupees(10_000_000)).toBe("₹1,00,000");
    expect(rupees(1999)).toBe("₹19.99");
    expect(rupees(105)).toBe("₹1.05");
  });
  it("shows a missing ratio as missing", () => expect(percent(null)).toBe("n/a"));
});

describe("route map", () => {
  const route = unsafeReport.new_routes![0]!;
  it("draws a service and its endpoint as one box", () => {
    const { nodes, edges } = visible(unsafeReport);
    expect(nodes.map((n) => n.id)).not.toContain("service:test-server");
    const drawn = edges.map((e) => `${e.from}>${e.to}`);
    expect(shortPairs(route).every((p) => drawn.includes(p))).toBe(true);
  });
  it("moves forward and ends on a cycle", () => {
    const { nodes, edges } = visible(unsafeReport);
    const place = layout(nodes, edges, false);
    for (const e of edges) expect(place.get(e.to)!.x).toBeGreaterThan(place.get(e.from)!.x);
    const loop = [...edges, { ...edges[0]!, from: edges[edges.length - 1]!.to, to: edges[0]!.from }];
    expect(layout(nodes, loop, true).size).toBe(nodes.length);
  });
  it("names the stations", () => expect(stations(route)).toEqual(["Internet", "test-server", "payout-live", "Money leaves"]));
});
