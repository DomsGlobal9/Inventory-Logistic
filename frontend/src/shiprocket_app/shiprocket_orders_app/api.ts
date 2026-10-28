import { http } from '../../core/http';
import type {
  ActionResult,
  BulkActionResult,
  CreateOrderResult,
  DeliveryAddressRequest,
  OrderDetail,
  OrderList,
  OrderListQuery,
  OrderRequest,
  UpdateOrderResult,
} from './types';

const BASE = '/api/v1/shiprocket/orders';

export const listOrders = (query: OrderListQuery) => http.get<OrderList>(BASE, query);
export const getOrder = (orderId: number) => http.get<OrderDetail>(`${BASE}/${orderId}`);
export const createOrder = (body: OrderRequest) => http.post<CreateOrderResult>(BASE, body);
export const updateOrder = (body: OrderRequest) => http.put<UpdateOrderResult>(BASE, body);
export const cancelOrders = (orderIds: number[]) => http.post<ActionResult>(`${BASE}/cancel`, { order_ids: orderIds });
export const changePickupLocation = (orderIds: number[], pickupLocation: string) =>
  http.patch<ActionResult>(`${BASE}/pickup-location`, { order_ids: orderIds, pickup_location: pickupLocation });
export const updateDeliveryAddress = (orderId: number, body: DeliveryAddressRequest) =>
  http.patch<ActionResult>(`${BASE}/${orderId}/delivery-address`, body);
export const updateDeliveryAddressBulk = (orderIds: number[], address: DeliveryAddressRequest) =>
  http.patch<BulkActionResult>(`${BASE}/delivery-address`, { order_ids: orderIds, address });
export const exportOrders = () => http.post<ActionResult>(`${BASE}/export`);
