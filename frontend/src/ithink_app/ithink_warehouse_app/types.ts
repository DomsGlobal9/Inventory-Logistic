import type { Pagination } from '../../core/pagination';

export interface State {
  id: number;
  name: string;
}

export interface StateList {
  country_id: number;
  total: number;
  states: State[];
}

export interface City {
  id: number;
  name: string;
}

export interface CityList {
  state_id: number;
  total: number;
  cities: City[];
}

export interface Warehouse {
  id: number | null;
  company_name: string | null;
  mobile: string | null;
  address1: string | null;
  address2: string | null;
  pincode: string | null;
  city: string | null;
  state: string | null;
  country: string | null;
  status: string | null;
}

export interface WarehouseList {
  warehouses: Warehouse[];
  pagination: Pagination;
}

export interface AddWarehouseRequest {
  company_name: string;
  address1: string;
  address2?: string;
  mobile: string;
  pincode: string;
  city_id: number;
  state_id: number;
  gps?: string;
}

export interface AddWarehouseResult {
  success: boolean;
  warehouse_id: number | null;
  message: string;
}
