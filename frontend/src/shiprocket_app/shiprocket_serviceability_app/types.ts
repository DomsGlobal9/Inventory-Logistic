export type ServiceabilityQuery = {
  pickup_postcode: string;
  delivery_postcode: string;
  order_id?: string;
  cod?: boolean;
  weight?: string;
  length?: string;
  breadth?: string;
  height?: string;
  declared_value?: string;
  mode?: 'Surface' | 'Air';
  is_return?: boolean;
  only_local?: boolean;
};

export interface CourierOption {
  courier_company_id: number;
  courier_name: string;
  rate: number | null;
  freight_charge: number | null;
  cod_charges: number | null;
  rto_charges: number | null;
  estimated_delivery_days: number | null;
  etd: string | null;
  mode: string | null;
  cod_available: boolean | null;
  rating: number | null;
  is_recommended: boolean;
}

export interface BlockedCourier {
  courier_company_id: number | null;
  courier_name: string | null;
  block_reason: string | null;
}

export interface ServiceabilityResult {
  serviceable: boolean;
  pickup_postcode: string;
  delivery_postcode: string;
  currency: string | null;
  total_couriers: number;
  recommended_courier_id: number | null;
  cheapest_courier_id: number | null;
  fastest_courier_id: number | null;
  couriers: CourierOption[];
  blocked_couriers: BlockedCourier[];
  message: string;
}
