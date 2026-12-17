import { readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

import ar from "./ar.json";
import fr from "./fr.json";

type Tree = { [k: string]: string | Tree };
function flatten(tree: Tree, prefix = ""): Record<string, string> {
  const out: Record<string, string> = {};
  for (const [k, v] of Object.entries(tree)) {
    if (typeof v === "string") out[prefix + k] = v;
    else Object.assign(out, flatten(v, `${prefix}${k}.`));
  }
  return out;
}
function sources(dir: string): string[] {
  return readdirSync(dir).flatMap((name) => {
    const p = join(dir, name);
    if (statSync(p).isDirectory()) return sources(p);
    return /\.(tsx?|jsx?)$/.test(name) && !/\.test\./.test(name) ? [p] : [];
  });
}
const FR = flatten(fr as unknown as Tree); // arrays (tour points) flatten to indexed keys
const AR = flatten(ar as unknown as Tree);
const params = (s: string) => [...s.matchAll(/\{\{(\w+)\}\}/g)].map((m) => m[1]).sort();

describe("translations", () => {
  it("FR and AR define exactly the same keys", () => {
    expect(Object.keys(AR).sort()).toEqual(Object.keys(FR).sort());
  });

  it("FR and AR use the same interpolation parameters", () => {
    const mismatched = Object.keys(FR).filter((k) => params(FR[k]!).join() !== params(AR[k] ?? "").join());
    expect(mismatched).toEqual([]);
  });

  it("every literal key used in the code exists", () => {
    const used = new Set<string>();
    for (const file of sources(join(dirname(fileURLToPath(import.meta.url)), ".."))) {
      for (const m of readFileSync(file, "utf8").matchAll(/\bt\(\s*"([a-z0-9_.]+)"/g)) used.add(m[1]!);
    }
    const missing = [...used].filter((k) => !(k in FR));
    expect(missing).toEqual([]);
    expect(used.size).toBeGreaterThan(500);
  });

  it("no translation is empty", () => {
    expect(Object.entries(FR).filter(([, v]) => !v.trim()).map(([k]) => k)).toEqual([]);
    expect(Object.entries(AR).filter(([, v]) => !v.trim()).map(([k]) => k)).toEqual([]);
  });
});
