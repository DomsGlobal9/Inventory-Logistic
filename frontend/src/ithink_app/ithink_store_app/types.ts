import type { Product } from '../ithink_types';

export interface Store {
  id: number | null;
  name: string | null;
  mobile: string | null;
  email: string | null;
  website: string | null;
  url: string | null;
  platform: string | null;
}

export interface StoreList {
  total: number;
  stores: Store[];
}

export interface Platform {
  id: number;
  name: string;
}

export interface StoreOrderList {
  platform_id: number;
  total: number;
  order_numbers: string[];
  message: string | null;
}

export interface StoreOrder {
  order_number: string | null;
  order_id: string | null;
  awb: string | null;
  order_date: string | null;
  total_amount: number | null;
  payment_mode: string | null;
  customer_name: string | null;
  customer_phone: string | null;
  customer_email: string | null;
  customer_address: string | null;
  customer_pincode: string | null;
  weight: number | null;
  products: Product[];
  pickup_address_id: number | null;
  return_address_id: number | null;
  store_id: number | null;
}

export interface StoreOrderDetails {
  platform_id: number;
  total: number;
  orders: StoreOrder[];
}
