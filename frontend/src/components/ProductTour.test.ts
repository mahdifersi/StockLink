import { describe, expect, it } from "vitest";

import ar from "@/i18n/ar.json";
import fr from "@/i18n/fr.json";

import { stepsFor, TOURS, type TourKey } from "./ProductTour";

type Step = { title: string; body: string; points: string[] };
const tours = (lang: typeof fr) => lang.tour as unknown as Record<TourKey, Record<string, Step>>;

describe("guided tour", () => {
  it("every step has a title, a body and the same number of points in French and Arabic", () => {
    for (const key of Object.keys(TOURS) as TourKey[]) {
      for (const step of TOURS[key]) {
        const f = tours(fr)[key][step.id];
        const a = tours(ar)[key][step.id];
        expect(f?.title && f.body && a?.title && a.body, `${key}.${step.id}`).toBeTruthy();
        expect(f!.points.length).toBeGreaterThan(0);
        expect(a!.points.length).toBe(f!.points.length);
      }
    }
  });

  it("only shows the services the role can use", () => {
    const warehouse = new Set(["catalog.view", "stock.view", "stock.adjust", "orders.view", "orders.prepare", "orders.handover", "returns.receive"]);
    const ids = stepsFor("WHOLESALER", (p) => warehouse.has(p)).map((s) => s.id);
    expect(ids).toEqual(["welcome", "home", "offers", "stock", "orders", "end"]);
    const owner = stepsFor("WHOLESALER", () => true).map((s) => s.id);
    expect(owner).toContain("promos");
    expect(owner).toContain("payments");
    const buyerWithoutTeam = stepsFor("RETAILER", (p) => p !== "team.manage").map((s) => s.id);
    expect(buyerWithoutTeam[0]).toBe("welcome");
    expect(buyerWithoutTeam.at(-1)).toBe("end");
  });
});
