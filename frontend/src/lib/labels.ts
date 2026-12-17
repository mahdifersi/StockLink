type Tone = "neutral" | "ok" | "warn" | "danger" | "info";

export const ORDER_TONE: Record<string, Tone> = {
  SUBMITTED: "warn", ACCEPTED: "info", PREPARING: "info", SHIPPED: "info", READY_FOR_PICKUP: "info",
  DELIVERED: "ok", COLLECTED: "ok", COMPLETED: "ok", REJECTED: "danger", CANCELLED: "danger", EXPIRED: "danger",
};
export const PAYMENT_TONE: Record<string, Tone> = { UNPAID: "warn", PAID: "ok", REFUNDED: "neutral" };
export const ORG_TONE: Record<string, Tone> = { DRAFT: "neutral", PENDING_REVIEW: "warn", APPROVED: "ok", REJECTED: "danger", SUSPENDED: "danger" };
export const INCIDENT_TONE: Record<string, Tone> = { OPEN: "warn", IN_REVIEW: "info", RESOLVED: "ok", CLOSED: "neutral" };
export const PRODUCT_TONE: Record<string, Tone> = { PENDING: "warn", APPROVED: "ok", REJECTED: "danger", MERGED: "neutral" };
export const ORDER_STATUSES = ["SUBMITTED", "ACCEPTED", "PREPARING", "SHIPPED", "READY_FOR_PICKUP", "DELIVERED", "COLLECTED", "COMPLETED", "REJECTED", "CANCELLED", "EXPIRED"];
