import { http } from '../../core/http';
import type { InventoryList, Product, ProductList } from './types';

const BASE = '/api/v1/shiprocket';

export const listProducts = (page: number, perPage = 10) => http.get<ProductList>(`${BASE}/products`, { page, per_page: perPage });
export const getProduct = (productId: number) => http.get<Product>(`${BASE}/products/${productId}`);
export const listInventory = (page: number, perPage = 10) => http.get<InventoryList>(`${BASE}/inventory`, { page, per_page: perPage });
