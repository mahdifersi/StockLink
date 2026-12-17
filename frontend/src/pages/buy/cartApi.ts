import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api } from "@/api/client";
import type { Cart } from "@/api/types";

export function useCart(addressId?: string | null) {
  return useQuery({ queryKey: ["cart", addressId ?? "default"], queryFn: () => api.get<Cart>("/api/v1/cart", {}, { address_id: addressId ?? undefined }) });
}

export function useSetLine() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: ({ offerId, qty }: { offerId: string; qty: number }) => api.put<Cart>("/api/v1/cart/lines/{offer_id}", { qty }, { offer_id: offerId }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ["cart"] });
      void qc.invalidateQueries({ queryKey: ["buy-dashboard"] });
    },
  });
}

export function useRemoveLine() {
  const qc = useQueryClient();
  return useMutation({
    mutationFn: (offerId: string) => api.del<Cart>("/api/v1/cart/lines/{offer_id}", { offer_id: offerId }),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ["cart"] }),
  });
}
