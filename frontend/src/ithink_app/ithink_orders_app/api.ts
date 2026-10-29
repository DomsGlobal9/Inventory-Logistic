import { http } from '../../core/http';
import type { MessageResult } from '../ithink_types';
import type {
  AwbList,
  CancelResult,
  CreateOrderRequest,
  CreateOrderResult,
  OrderCount,
  OrderList,
  OrderQuery,
  SyncOrderRequest,
  SyncOrderResult,
  TrackingList,
} from './types';

const BASE = '/api/v1/ithink/orders';

export const listOrders = (query: OrderQuery) => http.get<OrderList>(BASE, { ...query });
export const countOrders = (startDate: string, endDate: string) => http.get<OrderCount>(`${BASE}/count`, { start_date: startDate, end_date: endDate });
export const listAwbs = (start: string, end: string) => http.get<AwbList>(`${BASE}/awbs`, { start, end });
export const createOrder = (body: CreateOrderRequest) => http.post<CreateOrderResult>(BASE, body);
export const syncOrder = (body: SyncOrderRequest) => http.post<SyncOrderResult>(`${BASE}/sync`, body);
export const cancelOrders = (awbNumbers: string[]) => http.post<CancelResult>(`${BASE}/cancel`, { awb_numbers: awbNumbers });
export const updatePayment = (awbNumber: string) => http.post<MessageResult>(`${BASE}/update-payment`, { awb_number: awbNumber });
export const trackShipments = (awbNumbers: string[]) => http.get<TrackingList>(`${BASE}/track`, { awb_numbers: awbNumbers.join(',') });
