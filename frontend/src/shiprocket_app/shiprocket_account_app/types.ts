import type { Pagination } from '../../core/pagination';

export interface WalletBalance {
  balance: number;
  currency: string;
}

export interface StatementEntry {
  transaction_id: string | null;
  order_id: string | null;
  channel_order_id: string | null;
  awb_code: string | null;
  description: string | null;
  debit_amount: number | null;
  credit_amount: number | null;
  balance_amount: number | null;
  created_at: string | null;
}

export interface Statement {
  entries: StatementEntry[];
  pagination: Pagination;
}

export interface Discrepancies {
  total: number;
  discrepancies: Record<string, unknown>[];
  message: string | null;
}
