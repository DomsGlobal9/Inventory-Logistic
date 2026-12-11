// Mirrors src/inventory_app/schemas.py (backend).

export type ParcelState =
  | 'READY' | 'BOOKING' | 'BOOKED' | 'NEEDS_ATTENTION' | 'UNKNOWN' | 'WAITING_FOR_MONEY' | 'WAITING_FOR_SCALEEZY' | 'WAITING_FOR_COURIER' | 'CANCELLED';

export const PARCEL_STATUSES = [
  'BOOKED', 'PICKED_UP', 'IN_TRANSIT', 'OUT_FOR_DELIVERY', 'DELIVERED', 'FAILED_ATTEMPT',
  'RTO_INITIATED', 'RTO_DELIVERED', 'CANCELLED', 'LOST',
] as const;
export type ParcelStatus = (typeof PARCEL_STATUSES)[number];

export interface ParcelItem {
  sku: string | null;
  name: string;
  units: number;
  selling_price: number;
  hsn_code: string | null;
}

// Inventory's parcel.ready payload, as received.
export interface ParcelPayload {
  parcel_id: string;
  order_number?: string | null;
  dispatch_number?: string | null;
  order_date?: string | null;
  channel?: string | null;
  pickup?: { location_id: string; name?: string | null; address?: string | null; phone?: string | null };
  customer?: { name: string; phone?: string | null; email?: string | null; address?: { text: string; pincode?: string | null } };
  payment?: { method: string; cod_amount: number };
  items?: ParcelItem[];
  sub_total?: number | null;
  package?: { box?: string | null; length_cm: number; breadth_cm: number; height_cm: number; weight_kg: number };
  packed_by?: string | null;
  packed_at?: string | null;
}

export interface Parcel {
  parcel_id: string;
  client_id: string;
  order_number: string | null;
  dispatch_number: string | null;
  state: ParcelState;
  problem: string | null;
  provider: string | null;
  courier_name: string | null;
  awb: string | null;
  tracking_url: string | null;
  label_url: string | null;
  rate: number | null;
  status: ParcelStatus | null;
  status_at: string | null;
  received_at: string | null;
  booked_at: string | null;
  pending_updates: number;
  failed_updates: number;
  payload?: ParcelPayload | null;
}

export interface ParcelList {
  total: number;
  parcels: Parcel[];
}

export interface Shop {
  client_id: string;
  name: string | null;
  enabled: boolean;
  enabled_at: string | null;
  disabled_at: string | null;
}

export interface PickupMappingRequest {
  name?: string;
  postcode: string;
  shiprocket_location?: string;
  ithink_warehouse_id?: number;
}

export interface PickupMapping {
  client_id: string;
  location_id: string;
  name: string | null;
  postcode: string;
  shiprocket_location: string | null;
  ithink_warehouse_id: number | null;
  updated_at: string | null;
}

// Inventory's product (section 2.4 of their note). Most fields can be null.
export interface Product {
  sku: string;
  name: string;
  selling_price: number | null;
  mrp?: number | null;
  tax_rate?: number | null;
  hsn_code?: string | null;
  stock_quantity?: number | null;
  stock_by_location?: { location_id: string; name: string; available: number }[];
  is_active?: boolean;
  variant?: Record<string, string> | null;
  image_url?: string | null;
  category?: string | null;
  product_code?: string | null;
  updated_at?: string | null;
}

export interface ProductList {
  products: Product[];
  not_found: string[];
}

// Every product of a shop, a page at a time (their note, section 2.2a).
export interface ProductPage {
  products: Product[];
  next_cursor: string | null;
}

export interface ProductHit {
  sku: string;
  name: string;
  selling_price: number | null;
  image_url: string | null;
  variant: Record<string, string> | null;
}
