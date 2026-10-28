import { http } from '../../core/http';
import type { ShipmentDetail, ShipmentList } from './types';

const BASE = '/api/v1/shiprocket/shipments';

export const listShipments = (page: number, perPage = 10) => http.get<ShipmentList>(BASE, { page, per_page: perPage, sort: 'DESC' });
export const getShipment = (shipmentId: number) => http.get<ShipmentDetail>(`${BASE}/${shipmentId}`);
