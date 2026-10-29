import { http } from '../../core/http';
import type { Platform, StoreList, StoreOrderDetails, StoreOrderList } from './types';

const BASE = '/api/v1/ithink/stores';

export const listStores = () => http.get<StoreList>(BASE);
export const listPlatforms = () => http.get<Platform[]>(`${BASE}/platforms`);
export const listStoreOrders = (platformId: number, startDate: string, endDate: string) =>
  http.get<StoreOrderList>(`${BASE}/orders`, { platform_id: platformId, start_date: startDate, end_date: endDate });
export const getStoreOrderDetails = (platformId: number, orderNumbers: string[]) =>
  http.get<StoreOrderDetails>(`${BASE}/orders/details`, { platform_id: platformId, order_numbers: orderNumbers.join(',') });
