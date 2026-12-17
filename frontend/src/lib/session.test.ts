import { QueryClient, QueryObserver } from "@tanstack/react-query";
import { describe, expect, it } from "vitest";

import type { Me } from "@/api/types";

import { replaceSession } from "./session";

const anonymous = { authenticated: false } as Me;
const signedIn = { authenticated: true, active_organization: { id: "org-1" } } as unknown as Me;

describe("replaceSession", () => {
  it("notifies mounted observers of the new identity and drops private caches", async () => {
    const qc = new QueryClient();
    qc.setQueryData(["me"], anonymous);
    qc.setQueryData(["orders", "previous-org"], { results: [1] });
    const observer = new QueryObserver<Me>(qc, { queryKey: ["me"], queryFn: () => anonymous, staleTime: Infinity });
    const seen: (Me | undefined)[] = [];
    const unsubscribe = observer.subscribe((r) => seen.push(r.data));

    await replaceSession(qc, signedIn);

    expect(observer.getCurrentResult().data).toEqual(signedIn); // regression: qc.clear() left the guard on "anonymous"
    expect(seen.at(-1)).toEqual(signedIn);
    expect(qc.getQueryData(["orders", "previous-org"])).toBeUndefined();
    unsubscribe();
  });
});
