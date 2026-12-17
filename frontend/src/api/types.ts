/** Response payloads (mirrors backend serializers; request paths are checked against schema.d.ts). */

export type OrgKind = "RETAILER" | "WHOLESALER";
export type OrgStatus = "DRAFT" | "PENDING_REVIEW" | "APPROVED" | "REJECTED" | "SUSPENDED";
export type Role = "OWNER" | "BUYER" | "SALES" | "WAREHOUSE";

export interface OrgSummary { id: string; kind: OrgKind; status: OrgStatus; display_name: string; legal_name: string; role?: Role }
export interface ActiveOrg extends OrgSummary {
  role: Role;
  permissions: string[];
  public_reason: string;
  missing_fields: string[];
  governorate: string;
  city: string;
  subscription?: { active: boolean; plan: string | null; ends_at: string | null };
}
export interface Me {
  authenticated: boolean;
  user?: { id: number; email: string; first_name: string; last_name: string; preferred_language: "fr" | "ar"; email_verified: boolean; is_platform_admin: boolean; tutorials_seen?: string[]; otp?: { required: boolean; enrolled: boolean; verified: boolean } };
  memberships?: OrgSummary[];
  active_organization?: ActiveOrg | null;
}

export interface Page<T> { count: number; page: number; page_size: number; num_pages: number; results: T[] }

export interface Product {
  id: string; name_fr: string; name_ar: string; variant: string; net_content: string | null; net_unit: string; gtin: string;
  brand: string | null; category: { code: string; name_fr: string; name_ar: string }; photo_url: string | null; status: string;
}
export interface Tier { min_qty: number; unit_price_millimes: number }
export interface Offer {
  id: string; sku: string; version: number; product: Product; seller: { id: string; name: string; pickup_enabled?: boolean; pickup_address?: string; min_order_millimes?: number; opening_hours?: string; governorate?: string; city?: string };
  sale_unit: string; pieces_per_unit: number; min_qty: number; step_qty: number; lead_time_days: number; is_published: boolean; archived: boolean;
  base_price_millimes?: number; per_piece_millimes?: number; tiers?: Tier[]; next_tier?: Tier | null;
  available_qty?: number; in_stock?: boolean; is_favorite?: boolean; unavailable?: boolean;
  physical_qty?: number; reserved_qty?: number; stock_version?: number; low_stock_threshold?: number; low_stock?: boolean;
  comparable_count?: number; has_history?: boolean;
  delivery?: { available: boolean; error?: string; fee_millimes?: number; min_order_millimes?: number; free_threshold_millimes?: number | null; lead_time_days?: number };
}

export interface Address { id: string; label: string; recipient_name: string; phone: string; governorate: string; city: string; line: string; is_default: boolean; version: number }

export interface CartLine {
  offer_id: string; offer_version: number; sku: string; product: Product; sale_unit: string; pieces_per_unit: number; min_qty: number; step_qty: number;
  qty: number; pieces: number; unit_price_millimes: number; per_piece_millimes: number; tier_min_qty: number | null; next_tier: Tier | null;
  line_total_millimes: number; seen_unit_price_millimes: number; price_changed: boolean; available_qty: number; max_orderable_qty: number | null;
  next_valid_qty: number; problems: string[];
}
export interface DeliveryOption { available: boolean; error?: string; fee_millimes?: number; base_fee_millimes?: number; min_order_millimes?: number; lead_time_days?: number; free_threshold_millimes?: number | null }
export interface CartGroup {
  seller: { id: string; name: string; pickup_enabled: boolean; pickup_address: string };
  method: "DELIVERY" | "PICKUP"; address: Address | null; pickup_address: string; lines: CartLine[];
  subtotal_millimes: number; min_order_millimes: number | null; missing_millimes: number | null; fee_millimes: number | null;
  free_delivery_missing_millimes: number | null; total_millimes: number | null; lead_time_days: number | null;
  options: { DELIVERY: DeliveryOption; PICKUP: DeliveryOption }; errors: string[]; can_checkout: boolean;
}
export interface Cart { version: number; address: Address | null; groups: CartGroup[]; line_count: number }

export interface QuoteLine { offer_id: string; sku: string; qty: number; unit_price_millimes: number; tier_min_qty: number | null; line_total_millimes: number; pieces_per_unit: number; sale_unit: string; name_fr: string; name_ar: string; variant: string }
export interface QuoteGroup { seller_id: string; seller_name: string; method: string; address: Address | null; pickup_address: string; lead_time_days: number; subtotal_millimes: number; promo_code: string; discount_millimes: number; fee_millimes: number; total_millimes: number; lines: QuoteLine[] }
export interface Quote { quote_id: string; cart_version: number; expires_at: string; total_millimes: number; groups: QuoteGroup[]; disclaimer: string }
export interface ConfirmResult { checkout_group_id: string; total_millimes: number; orders: { id: string; reference: string; seller_name: string; discount_millimes?: number; total_millimes: number; method: string }[]; replayed: boolean }

export interface PromoResult { code: string; discount_millimes: number; error: string | null; details: Record<string, number | string>; description: string }
export interface PromoPreview extends PromoResult { seller_id: string; subtotal_millimes: number }
export interface PromoCode {
  id: string; code: string; description: string; kind: "PERCENT" | "AMOUNT"; percent_bp: number | null; amount_millimes: number | null;
  min_subtotal_millimes: number; starts_at: string | null; ends_at: string | null; max_uses: number | null; max_uses_per_buyer: number | null;
  is_active: boolean; version: number; created_at: string; uses: number; discount_total_millimes: number;
}

export interface NextAction { action: string; target: string | null; reason_required: boolean; confirm: boolean }
export interface OrderSummary {
  id: string; reference: string; status: string; payment_status: string; method: string; buyer_name: string; seller_name: string;
  buyer_id: string; seller_id: string; submitted_at: string; accept_deadline: string; overdue: boolean; ship_city: string; ship_governorate: string;
  version: number; side: "BUYER" | "SELLER" | "ADMIN"; subtotal_millimes?: number; promo_code?: string; discount_millimes?: number; fee_millimes?: number; total_millimes?: number; next_actions?: NextAction[];
}
export interface OrderItem { id: number; offer_id: string; sku: string; product_name_fr: string; product_name_ar: string; variant: string; sale_unit: string; pieces_per_unit: number; qty: number; returned_qty: number; unit_price_millimes?: number; tier_min_qty?: number | null; line_total_millimes?: number }
export interface IncidentSummary { id: string; kind: string; status: string; created_at: string; order_id: string; version: number; admin_intervention: boolean; order_reference?: string; buyer_name?: string; seller_name?: string }
export interface OrderDetail extends OrderSummary {
  recipient_name: string; recipient_phone: string; ship_line: string; pickup_address: string; lead_time_days: number;
  accepted_at: string | null; shipped_at: string | null; handed_over_at: string | null; completed_at: string | null; closed_reason: string;
  items: OrderItem[]; events: { from_status: string; to_status: string; comment: string; actor: string; created_at: string; data: Record<string, unknown> }[];
  payments: { kind: string; amount_millimes: number; method: string; reference: string; occurred_on: string; recorded_at: string }[];
  incidents: IncidentSummary[]; unread_messages: number;
}
export interface ReorderPreview {
  order_id: string; reference: string; seller_name: string; previous_goods_millimes: number; new_goods_millimes: number; difference_millimes: number;
  lines: { order_item_id: number; offer_id: string; sku: string; name_fr: string; name_ar: string; previous_qty: number; qty: number; qty_note: string | null; previous_unit_price_millimes: number; previous_line_total_millimes: number; unit_price_millimes: number | null; line_total_millimes: number | null; difference_millimes: number | null; addable: boolean; problems: string[]; available_qty?: number }[];
}
export interface Message { id: string; body: string; author: string; author_organization: string; mine: boolean; created_at: string }

export interface ComparisonRow extends Offer {
  proposal: { lots: number; pieces_delivered: number; surplus_pieces: number; unit_price_millimes: number; tier_min_qty: number | null; goods_millimes: number; per_piece_millimes: number } | null;
  available_for_need: boolean; pickup_enabled: boolean;
  delivery: { available: boolean; error?: string; method?: string; fee_millimes?: number; missing_for_minimum_millimes?: number; lead_time_days?: number; cart_subtotal_millimes?: number; min_order_millimes?: number };
}
export interface Comparison { product: Product; need_pieces: number | null; address: { id: string; label: string; governorate: string; city: string } | null; method: string | null; offers: ComparisonRow[]; best: { per_piece?: string; goods_amount?: string; total_with_fees?: string } }

export interface Balance { offer_id: string; sku: string; product_name_fr: string; product_name_ar: string; variant: string; sale_unit: string; pieces_per_unit: number; physical_qty: number; reserved_qty: number; available_qty: number; low_stock_threshold: number; low_stock: boolean; version: number; archived: boolean; updated_at: string }
export interface Movement { id: number; physical_delta: number; reserved_delta: number; physical_after: number; reserved_after: number; reason: string; comment: string; reference_type: string; reference_id: string; actor: string | null; created_at: string }

export interface ImportBatch {
  id: string; client_import_id: string; file_name: string; status: string; created_at: string; applied_at: string | null; can_confirm: boolean;
  summary: { rows: number; creates: number; updates: number; unchanged: number; error_count: number; error_lines: number };
  errors: { line: number; sku: string; column: string; code: string; message: string; value: string }[];
  rows: { line: number; sku: string; name_fr: string; action: string; base_price_millimes: number; physical_qty: number; pieces_per_unit: number; changes?: Record<string, [unknown, unknown]> }[];
  result: { created?: number; updated?: number };
}

export interface DeliveryRule { id: string; governorate: string; city: string; min_order_millimes: number; fee_millimes: number; free_threshold_millimes: number | null; lead_time_days: number; is_active: boolean; version: number }
export interface Organization {
  id: string; kind: OrgKind; status: OrgStatus; legal_name: string; display_name: string; phone: string; governorate: string; city: string; address_line: string; business_id: string;
  public_reason: string; submitted_at: string | null; approved_at: string | null; opening_hours: string; description: string; pickup_enabled: boolean; pickup_address: string;
  pickup_lead_time_days: number; min_order_millimes: number; version: number; missing_fields?: string[]; documents?: { id: string; original_name: string; size: number; created_at: string }[];
}
export interface Member { id: number; email: string; full_name: string; role: Role; status: string; created_at: string }
export interface Invitation { id: string; email: string; role: Role; status: string; expires_at: string; created_at: string; expired?: boolean }
export interface Plan { id: number; code: string; name: string; monthly_price_millimes: number; max_published_offers: number; max_active_members: number; duration_days: number; is_trial: boolean; is_active: boolean; position: number }
export interface SubscriptionPeriod { id: string; plan: Plan; status: string; starts_at: string; ends_at: string; expired: boolean; receipt: { number: string; amount_millimes: number; paid_at: string; method: string; reference: string } | null; organization?: { id: string; name: string } }
export interface PlanRequest { id: string; plan: Plan; status: string; created_at: string; decided_at: string | null; decision_reason: string; keep_offer_ids: string[]; keep_membership_ids: number[]; organization: { id: string; name: string } }
export interface Metrics { delivered_volume_millimes: number; delivered_orders: number; payments_millimes: number; refunds_millimes: number; net_collected_millimes: number; orders_submitted: number; orders_submitted_millimes: number }
export interface Notification { id: string; kind: string; title: string; link: string; read: boolean; created_at: string }
export interface Governorate { code: string; name_fr: string; name_ar: string }
export interface Category { id: number; code: string; name_fr: string; name_ar: string; parent: string | null; position: number; is_active: boolean }
export interface Seller { id: string; name: string; governorate: string; city: string; pickup_enabled: boolean; min_order_millimes: number; delivers_to_address: boolean; delivery_fee_millimes: number | null; lead_time_days: number | null; followed: boolean }
export interface AuditEntry { id: number; action: string; actor: string | null; target_type: string; target_id: string; public_reason: string; internal_note: string; data: Record<string, unknown>; organization: string | null; created_at: string }
