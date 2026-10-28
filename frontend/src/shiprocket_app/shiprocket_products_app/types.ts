import type { Pagination } from '../../core/pagination';

export interface Product {
  id: number | null;
  sku: string | null;
  name: string | null;
  category_name: string | null;
  hsn: string | null;
  mrp: number | null;
  cost_price: number | null;
  quantity: number | null;
  weight: string | null;
  dimensions: string | null;
  status: string | null;
  type: string | null;
  created_at: string | null;
}

export interface ProductList {
  products: Product[];
  pagination: Pagination;
}

export interface InventoryItem {
  id: number | null;
  sku: string | null;
  name: string | null;
  category_name: string | null;
  total_quantity: number | null;
  available_quantity: number | null;
  blocked_quantity: number | null;
  updated_on: string | null;
}

export interface InventoryList {
  inventory: InventoryItem[];
  pagination: Pagination;
}
