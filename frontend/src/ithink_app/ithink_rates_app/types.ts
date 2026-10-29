export interface ZoneRates {
  from_pincode: string;
  zones: string[];
  couriers: { courier: string; rates: Record<string, number | null> }[];
}

export interface PincodeCourier {
  courier: string;
  prepaid: boolean;
  cod: boolean;
  pickup: boolean;
  district: string | null;
  state_code: string | null;
  sort_code: string | null;
}

export interface PincodeCheck {
  pincode: string;
  serviceable: boolean;
  couriers: PincodeCourier[];
  message: string | null;
}
