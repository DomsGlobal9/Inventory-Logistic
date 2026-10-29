export type QuoteQuery = {
  pickup_postcode: string;
  delivery_postcode: string;
  weight: string;
  cod: boolean;
  declared_value?: string;
  length?: string;
  breadth?: string;
  height?: string;
  mode?: 'Surface' | 'Air';
};

export interface Quote {
  provider: string;
  courier_id: string;
  courier_name: string;
  rate: number | null;
  freight_charge: number | null;
  cod_charges: number | null;
  estimated_delivery_days: number | null;
  etd: string | null;
  mode: string | null;
  cod_available: boolean | null;
  rating: number | null;
  recommended: boolean;
}

export interface ProviderResult {
  provider: string;
  status: 'ok' | 'timeout' | 'error';
  quotes: number;
  duration_ms: number;
  message: string | null;
}

export interface QuoteResponse {
  serviceable: boolean;
  pickup_postcode: string;
  delivery_postcode: string;
  total_quotes: number;
  cheapest: Quote | null;
  fastest: Quote | null;
  quotes: Quote[];
  providers: ProviderResult[];
}

export interface ShipmentAddress {
  name: string;
  phone: string;
  email: string;
  address: string;
  address_2?: string;
  city: string;
  state: string;
  pincode: string;
}

export interface ShipmentItem {
  name: string;
  sku?: string;
  quantity: number;
  price: number;
  hsn_code: string;
}

export interface BookShipmentRequest {
  provider: string;
  courier_id: string;
  order_number: string;
  pickup: { postcode: string; shiprocket_location?: string; ithink_warehouse_id?: number };
  customer: ShipmentAddress;
  items: ShipmentItem[];
  payment: 'prepaid' | 'cod';
  weight: number;
  length: number;
  breadth: number;
  height: number;
  shipping_charges?: number;
  discount?: number;
  reseller_name?: string;
}

export interface BookShipmentResult {
  booked: boolean;
  provider: string;
  order_number: string;
  courier_id: string;
  courier_name: string | null;
  awb: string | null;
  provider_order_id: string | null;
  shipment_id: string | null;
  tracking_url: string | null;
  pickup_scheduled_date: string | null;
  message: string;
}
