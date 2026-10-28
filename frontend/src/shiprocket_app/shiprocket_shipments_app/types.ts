import type { Pagination } from '../../core/pagination';

export interface ShipmentSummary {
  id: number | null;
  order_id: number | null;
  awb: string | null;
  status: string | null;
  payment_method: string | null;
  created_at: string | null;
  products: { name: string | null; sku: string | null; quantity: number | null }[];
}

export interface ShipmentList {
  shipments: ShipmentSummary[];
  pagination: Pagination;
}

export interface ShipmentDetail {
  id: number | null;
  order_id: number | null;
  status_code: number | null;
  status: string | null;
  courier: string | null;
  awb: string | null;
  awb_assign_date: string | null;
  pickup_generated_date: string | null;
  method: string | null;
  weight: number | null;
  dimensions: string | null;
  quantity: number | null;
  cost: number | null;
  cod_charges: number | null;
  total: number | null;
  shipping_address: { address: string | null; address_2: string | null; city: string | null; state: string | null; pincode: string | null; country: string | null } | null;
  shipped_date: string | null;
  delivered_date: string | null;
  returned_date: string | null;
  label_url: string | null;
  manifest_url: string | null;
  created_at: string | null;
}
