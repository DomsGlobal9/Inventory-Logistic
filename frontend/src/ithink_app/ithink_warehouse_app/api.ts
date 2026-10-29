import { http } from '../../core/http';
import type { AddWarehouseRequest, AddWarehouseResult, CityList, StateList, Warehouse, WarehouseList } from './types';

const BASE = '/api/v1/ithink';

export const listStates = () => http.get<StateList>(`${BASE}/states`);
export const listCities = (stateId: number) => http.get<CityList>(`${BASE}/cities`, { state_id: stateId });
export const listWarehouses = (page = 1, perPage = 10, search?: string) =>
  http.get<WarehouseList>(`${BASE}/warehouses`, { page, per_page: perPage, search });
export const getWarehouse = (warehouseId: number) => http.get<Warehouse>(`${BASE}/warehouses/${warehouseId}`);
export const addWarehouse = (body: AddWarehouseRequest) => http.post<AddWarehouseResult>(`${BASE}/warehouses`, body);
