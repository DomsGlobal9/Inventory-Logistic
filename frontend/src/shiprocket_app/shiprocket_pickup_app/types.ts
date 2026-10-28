export interface PickupLocation {
  id: number | null;
  pickup_location: string | null;
  name: string | null;
  email: string | null;
  phone: string | null;
  address: string | null;
  address_2: string | null;
  city: string | null;
  state: string | null;
  country: string | null;
  pin_code: string | null;
  status: number | null;
  phone_verified: boolean | null;
  is_primary_location: boolean | null;
}

export interface PickupLocationList {
  company_name: string | null;
  total: number;
  allow_more: boolean | null;
  pickup_locations: PickupLocation[];
}

export interface AddPickupLocationRequest {
  pickup_location: string;
  name: string;
  email: string;
  phone: string;
  address: string;
  address_2?: string;
  city: string;
  state: string;
  country: string;
  pin_code: string;
}

export interface AddPickupLocationResult {
  success: boolean;
  pickup_id: number | null;
  company_name: string | null;
  pickup_location: PickupLocation;
  message: string;
}
