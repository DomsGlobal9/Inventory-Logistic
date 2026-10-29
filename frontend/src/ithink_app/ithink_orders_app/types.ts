import type { AwbResult, Product } from '../ithink_types';

export interface OrderAddress {
  name: string;
  address: string;
  address_2?: string;
  pincode: string;
  city?: string;
  state?: string;
  country?: string;
  phone: string;
  email?: string;
}

export interface OrderItem {
  name: string;
  sku?: string;
  quantity: number;
  price: number;
  hsn_code: string;
}

export interface SyncOrderRequest {
  order_number: string;
  order_date?: string;
  total_amount: number;
  customer: OrderAddress;
  products: OrderItem[];
  length: number;
  width: number;
  height: number;
  weight: number;
  payment_mode: 'prepaid' | 'cod';
  shipping_charges?: number;
  total_discount?: number;
  reseller_name?: string;
}

export interface CreateOrderRequest extends SyncOrderRequest {
  pickup_address_id: number;
  return_address_id?: number;
  courier?: string;
  service_type?: 'air' | 'surface';
  order_type?: 'forward' | 'reverse';
}

export interface CreateOrderResult {
  success: boolean;
  order_number: string | null;
  awb: string | null;
  courier: string | null;
  tracking_url: string | null;
  message: string;
}

export interface SyncOrderResult {
  success: boolean;
  order_number: string | null;
  message: string;
}

export interface OrderCharges {
  forward: number | null;
  rto: number | null;
  cod: number | null;
  gst: number | null;
  total: number | null;
  zone: string | null;
  weight: number | null;
  billed: boolean;
}

export interface Order {
  awb: string | null;
  order_number: string | null;
  sub_order: string | null;
  order_date: string | null;
  awb_created_date: string | null;
  total_amount: number | null;
  payment_mode: string | null;
  customer_name: string | null;
  customer_phone: string | null;
  customer_email: string | null;
  customer_address: string | null;
  customer_pincode: string | null;
  courier: string | null;
  status: string | null;
  last_scan_at: string | null;
  expected_delivery_date: string | null;
  weight: number | null;
  products: Product[];
  charges: OrderCharges | null;
  remittance_amount: number | null;
  pickup_address_id: number | null;
  return_address_id: number | null;
}

export interface OrderList {
  orders: Order[];
  pagination: { page: number; per_page: number; count: number; has_next: boolean };
}

export interface OrderQuery {
  start_date?: string;
  end_date?: string;
  awb_numbers?: string;
  order_no?: string;
  page?: number;
}

export interface OrderCount {
  start_date: string;
  end_date: string;
  total: number;
}

export interface AwbList {
  total: number;
  awbs: string[];
  message: string | null;
}

export interface CancelResult {
  success: boolean;
  message: string;
  results: AwbResult[];
}

export interface TrackingScan {
  status: string | null;
  status_code: string | null;
  location: string | null;
  remark: string | null;
  reason: string | null;
  date_time: string | null;
}

export interface Tracking {
  awb: string;
  found: boolean;
  message: string | null;
  courier: string | null;
  order_type: string | null;
  order_number: string | null;
  payment: string | null;
  current_status: string | null;
  current_status_code: string | null;
  cancel_status: string | null;
  expected_delivery_date: string | null;
  pickup_date: string | null;
  delivery_date: string | null;
  out_for_delivery_count: number | null;
  customer_name: string | null;
  customer_city: string | null;
  customer_pincode: string | null;
  last_scan: TrackingScan | null;
  scans: TrackingScan[];
}

export interface TrackingList {
  total: number;
  shipments: Tracking[];
}
