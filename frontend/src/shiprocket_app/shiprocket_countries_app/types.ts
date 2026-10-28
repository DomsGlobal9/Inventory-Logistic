export interface Country {
  id: number | null;
  name: string | null;
  iso_code_2: string | null;
  iso_code_3: string | null;
  isd_code: string | null;
  postcode_required: boolean | null;
}

export interface CountryList {
  total: number;
  countries: Country[];
}

export interface Zone {
  id: number | null;
  code: string | null;
  state_code: string | null;
  name: string | null;
}

export interface ZoneList {
  country_id: number;
  total: number;
  zones: Zone[];
}

export interface PostcodeDetails {
  postcode: string;
  city: string | null;
  state: string | null;
  state_code: string | null;
  country: string | null;
  localities: string[];
  latitude: string | null;
  longitude: string | null;
}
