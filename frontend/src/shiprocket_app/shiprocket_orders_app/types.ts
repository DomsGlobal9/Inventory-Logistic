export type PaymentMethod = 'COD' | 'Prepaid';

export interface CustomerAddress {
  first_name: string;
  last_name?: string;
  address: string;
  address_2?: string;
  city: string;
  state: string;
  country: string;
  pincode: string;
  email?: string;
  phone: string;
}

export interface OrderItem {
  name: string;
  sku?: string; // generated from the name by the backend when empty
  units: number;
  selling_price: number;
  discount?: number;
  tax?: number;
  hsn?: string;
}

export interface OrderRequest {
  channel_order_id: string;
  pickup_location: string;
  billing: CustomerAddress;
  shipping?: CustomerAddress;
  items: OrderItem[];
  payment_method: PaymentMethod;
  shipping_charges?: number;
  total_discount?: number;
  length: number;
  breadth: number;
  height: number;
  weight: number;
  reseller_name?: string;
}

export interface OrderProduct {
  name: string | null;
  sku: string | null;
  quantity: number | null;
  selling_price: number | null;
}

export interface OrderShipment {
  id: number | null;
  awb: string | null;
  courier: string | null;
  etd: string | null;
}

export interface OrderSummary {
  id: number | null;
  channel_order_id: string | null;
  customer_name: string | null;
  customer_phone: string | null;
  pickup_location: string | null;
  payment_method: string | null;
  total: number | null;
  status: string | null;
  created_at: string | null;
  products: OrderProduct[];
  shipments: OrderShipment[];
}

export interface OrderDetail extends OrderSummary {
  customer_email: string | null;
  customer_address: string | null;
  customer_address_2: string | null;
  customer_city: string | null;
  customer_state: string | null;
  customer_pincode: string | null;
  customer_country: string | null;
  order_date: string | null;
  net_total: number | null;
}

export interface OrderList {
  orders: OrderSummary[];
  pagination: { total: number; count: number; per_page: number; current_page: number; total_pages: number };
}

export type OrderListQuery = {
  page?: number;
  per_page?: number;
  search?: string;
  filter_by?: 'status' | 'payment_method';
  filter?: string;
};

export interface CreateOrderResult {
  order_id: number | null;
  shipment_id: number | null;
  channel_order_id: string;
  status: string | null;
  sub_total: number;
  message: string;
}

export interface UpdateOrderResult {
  success: boolean;
  partially_updated: boolean;
  not_updated_fields: string[];
  message: string;
}

export interface DeliveryAddressRequest {
  customer_name: string;
  phone: string;
  address: string;
  address_2?: string;
  city: string;
  state: string;
  country: string;
  pincode: string;
  email?: string;
}

export interface ActionResult {
  success: boolean;
  message: string;
}

export interface BulkActionResult {
  success: boolean;
  updated: number[];
  failed: { order_id: number; message: string }[];
  message: string;
}
