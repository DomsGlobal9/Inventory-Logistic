// Boutiques' shipping wallets (backend: src/wallet_app). Amounts are rupees.

export interface RechargeState {
  recharge_enabled: boolean;
  recharge_mode: string | null;
  recharge_message: string | null;
}

export interface Wallet extends RechargeState {
  boutique_id: string;
  enabled: boolean;
  available: number;
  held: number;
  currency: string;
  extra_limit: number; // how far below zero a booking may go
  can_spend: number; // available + extra_limit
  min_recharge: number;
}

export interface StaffWallet extends Wallet {
  boutique_name: string;
  has_wallet: boolean;
  enabled_by: string | null;
  enabled_at: string | null;
  updated_at: string | null;
}

export interface StaffWalletList extends RechargeState {
  total: number;
  wallets: StaffWallet[];
}

export type TransactionKind = 'RECHARGE' | 'HOLD' | 'CAPTURE' | 'RELEASE' | 'REFUND' | 'ADJUSTMENT';

export interface Transaction {
  id: number;
  kind: TransactionKind;
  amount: number;
  available_change: number;
  held_change: number;
  available_after: number;
  held_after: number;
  shipment_id: number | null;
  order_number: string | null;
  recharge_id: number | null;
  note: string | null;
  by: string | null;
  created_at: string;
}

export interface Recharge {
  id: number;
  boutique_id: string;
  amount: number; // what was paid
  fee: number | null; // Razorpay's fee, GST included (kept out of the payment)
  tax: number | null; // the GST part of fee
  credited: number | null; // what went into the wallet: amount - fee
  currency: string;
  mode: string;
  status: 'CREATED' | 'PAID' | 'FAILED';
  razorpay_order_id: string | null;
  razorpay_payment_id: string | null;
  credited_via: string | null;
  message: string | null;
  created_at: string;
  paid_at: string | null;
}

export interface CheckoutOptions {
  key_id: string;
  order_id: string;
  amount: number; // paise, as Checkout wants it
  currency: string;
  name: string;
  description: string;
  receipt: string;
  mode: string;
}

export interface RechargeStart {
  recharge: Recharge;
  checkout: CheckoutOptions;
}

export interface CheckoutSuccess {
  razorpay_order_id: string;
  razorpay_payment_id: string;
  razorpay_signature: string;
}

export interface CheckReport {
  ok: boolean;
  wallets: number;
  problems: { boutique_id: string; what: string; expected: number; actual: number }[];
}
