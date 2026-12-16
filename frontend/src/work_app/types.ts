// What the staff calls answer (backend: src/wallet_app/route.py, src/boutique_app). Amounts are whole paise.

export type OwnerKind = 'shop' | 'boutique';
export interface Owner {
  kind: OwnerKind;
  owner_id: string;
}

export interface WalletRow {
  wallet_id: number;
  name: string | null;
  in_use: boolean; // parcels are paid from it
  balance_paise: number;
  held_paise: number;
  extra_limit_paise: number;
  can_spend_paise: number;
  low: boolean;
  low_line_paise: number;
  min_recharge_paise: number;
  owners: Owner[];
  enforced: boolean | null;
  cod_set_off_agreed_at: string | null;
}

export interface Safety {
  shops_have_paise: number;
  we_have_paise: number;
  all_known: boolean;
  covered: boolean | null;
  short_paise: number | null;
}

export interface Entry {
  id: number;
  kind: string;
  text: string;
  amount_paise: number;
  held_paise: number;
  balance_after: number;
  ref_kind: 'parcel' | 'shipment' | null;
  ref_id: string | null;
  ref_name: string | null; // DSP-000041
  utr: string | null;
  reason: string | null;
  by: string;
  created_at: string;
}

export type PaymentState = 'PENDING' | 'CONFIRMED' | 'REJECTED' | 'REVERSED';
export interface Payment {
  id: number;
  wallet_id: number;
  amount_paise: number;
  utr: string;
  method: 'UPI' | 'BANK' | 'ONLINE';
  state: PaymentState;
  note: string | null;
  requested_by: string;
  decided_by: string | null;
  decided_at: string | null;
  created_at: string;
}

export interface Issue {
  id: number;
  kind: string;
  key: string; // "waiting-for-us:<parcel>"
  severity: 'info' | 'warn' | 'urgent';
  message: string;
  opened_at: string;
  closed_at: string | null;
  closed_by: string | null;
  closed_note: string | null;
}

export type AccountId = 'shiprocket' | 'ithink' | 'bank';
export interface Account {
  account: AccountId;
  balance_paise: number | null;
  recorded_at: string | null;
  source: 'PARTNER' | 'STAFF' | null;
  spend_per_day_paise: number | null;
  days_left: number | null;
  level: 'unknown' | 'ok' | 'low' | 'urgent';
}

export interface CodRow {
  wallet_id: number;
  name: string | null;
  owners: Owner[];
  set_off_agreed: boolean;
  wallet_balance_paise: number;
  expected_paise: number;
  received_paise: number;
  claims_paise: number;
  paid_out_paise: number;
  set_off_paise: number;
  to_pay_paise: number;
}
export interface CodEntry {
  id: number;
  kind: 'EXPECTED' | 'NO_LONGER' | 'RECEIVED' | 'CLAIM' | 'PAID_OUT' | 'SET_OFF' | string;
  amount_paise: number;
  ref_id: string | null;
  ref_name: string | null;
  bank_ref: string | null;
  note: string | null;
  by: string;
  created_at: string;
}
export interface CodImport {
  paid: number;
  recorded: number;
  already: number;
  unknown: { awb?: string }[];
}

export type WeightState = 'CHARGED' | 'DISPUTED' | 'WON' | 'LOST';
export interface Weight {
  id: number;
  ref_kind: string;
  ref_id: string;
  ref_name: string | null;
  amount_paise: number;
  packed_kg: string | null;
  charged_kg: string | null;
  proof_url: string | null;
  state: WeightState;
  dispute_note: string | null;
  created_at: string;
  decided_at: string | null;
}

export interface MoneySettings {
  enabled: boolean;
  margin_paise: number;
  gst_percent: number;
  ithink_rate_includes_gst: boolean;
  shiprocket_rate_includes_gst: boolean;
  auto_extra_limit_paise: number;
  absorb_cap_paise: number;
  min_recharge_paise: number;
  razorpay_fee_paid_by: 'shop' | 'scaleezy';
  low_wallet_paise: number;
  return_percent: number;
  cod_enabled: boolean;
  cod_limit_paise: number | null;
  store_registration: boolean;
}
export interface SettingsAnswer {
  settings: MoneySettings;
  history: { id: number; name: keyof MoneySettings; value: unknown; by: string; created_at: string }[];
  margin_rules: { id: number; wallet_id: number | null; margin_paise: number; starts_at: string; by: string }[];
}

export type PickupStatus = 'PENDING_APPROVAL' | 'REJECTED' | 'VERIFYING' | 'READY' | 'RETIRED';
export interface Pickup {
  id: number;
  boutique_id: string;
  boutique_name: string | null;
  label: string | null;
  contact_name: string;
  phone: string;
  email: string;
  address: string;
  address_2: string | null;
  city: string;
  state: string;
  pincode: string;
  status: PickupStatus;
  reject_reason: string | null;
  problem: string | null;
  reviewed_by: string | null;
  tries: number | null;
  retry_at: string | null;
  created_at: string;
  partners: Record<string, { ready: boolean; reference: string | null; detail: string | null }>;
}

export type StoresShown = 'todo' | 'waiting' | 'ready' | 'all';
export interface ShopStore {
  id: number;
  client_id: string;
  shop_name: string | null;
  location_id: string;
  name: string | null;
  contact_name: string;
  phone: string;
  email: string;
  address: string;
  address_2: string | null;
  city: string;
  state: string;
  pincode: string;
  status: 'VERIFYING' | 'READY';
  by_hand: boolean;
  todo: string | null;
  problem: string | null;
  ask_shop: string | null;
  can_retry: boolean;
  phone_unverified: boolean;
  partners: Pickup['partners'];
  created_at: string;
}

export interface Shipment {
  id: number;
  boutique_id: string;
  boutique_name: string | null;
  order_number: string;
  status: string;
  status_text: string | null;
  status_at: string | null;
  courier_name: string | null;
  awb: string | null;
  rate: number | null;
  payment: string;
  cod_amount: number;
  provider: string;
  problem: string | null;
  label_url: string | null;
  partner_tracking_url: string | null;
  created_at: string;
}
