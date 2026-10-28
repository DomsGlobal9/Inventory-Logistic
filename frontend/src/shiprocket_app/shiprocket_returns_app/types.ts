import type { Pagination } from '../../core/pagination';
import type { CustomerAddress, OrderItem, OrderSummary } from '../shiprocket_orders_app/types';

export interface ReturnItem extends OrderItem {
  return_reason?: string;
}

export interface CreateReturnRequest {
  channel_order_id: string;
  customer: CustomerAddress;
  return_to: CustomerAddress;
  items: ReturnItem[];
  payment_method: 'Prepaid' | 'COD';
  total_discount?: number;
  length: number;
  breadth: number;
  height: number;
  weight: number;
}

export interface CreateReturnResult {
  order_id: number | null;
  shipment_id: number | null;
  channel_order_id: string;
  status: string | null;
  sub_total: number;
  message: string;
}

export interface ReturnList {
  returns: OrderSummary[];
  pagination: Pagination;
}
