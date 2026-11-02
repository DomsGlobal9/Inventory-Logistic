import { http } from '../core/http';
import type {
  Parcel, ParcelList, ParcelState, PickupMapping, PickupMappingRequest, Product, ProductHit, ProductList, ProductPage, Shop,
} from './types';

const BASE = '/api/v1/inventory';
const seg = (value: string) => encodeURIComponent(value);

// Parcels
export const listParcels = (q: { client_id?: string; state?: ParcelState | ''; limit: number; offset: number }) =>
  http.get<ParcelList>(`${BASE}/parcels`, q);
export const getParcel = (parcelId: string) => http.get<Parcel>(`${BASE}/parcels/${seg(parcelId)}`);
// Parcels are booked by themselves; this is for one that needed attention, once fixed.
export const bookAgain = (parcelId: string) => http.post<Parcel>(`${BASE}/parcels/${seg(parcelId)}/book-again`);
// Cash on delivery that has reached us (Inventory's `cod_collected`).
export const recordCash = (parcelId: string, body: { amount: number }) => http.post<Parcel>(`${BASE}/parcels/${seg(parcelId)}/cash`, body);

// Shops (switching on / off happens in Inventory)
export const listShops = () => http.get<Shop[]>(`${BASE}/shops`);
export const switchShopOn = (clientId: string, name?: string) => http.put<Shop>(`${BASE}/shops/${seg(clientId)}`, name ? { name } : {});
export const switchShopOff = (clientId: string) => http.del<Shop>(`${BASE}/shops/${seg(clientId)}`);

// Store → partner pickup
export const listPickups = (clientId: string) => http.get<PickupMapping[]>(`${BASE}/shops/${seg(clientId)}/pickups`);
export const mapPickup = (clientId: string, locationId: string, body: PickupMappingRequest) =>
  http.put<PickupMapping>(`${BASE}/shops/${seg(clientId)}/pickups/${seg(locationId)}`, body);

// Products (read from Inventory)
export const getProduct = (clientId: string, sku: string, locationId?: string) =>
  http.get<Product>(`${BASE}/shops/${seg(clientId)}/products/${seg(sku)}`, { location_id: locationId });
export const getProducts = (clientId: string, skus: string, locationId?: string) =>
  http.get<ProductList>(`${BASE}/shops/${seg(clientId)}/products`, { skus, location_id: locationId });
export const listAllProducts = (clientId: string, q: { cursor?: string; limit?: number; updated_since?: string; location_id?: string }) =>
  http.get<ProductPage>(`${BASE}/shops/${seg(clientId)}/products`, q);
export const searchProducts = (clientId: string, q: string, limit = 10) =>
  http.get<ProductHit[]>(`${BASE}/shops/${seg(clientId)}/products/search`, { q, limit });
