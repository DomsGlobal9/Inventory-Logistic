import { http } from '../../core/http';
import type { CountryList, PostcodeDetails, ZoneList } from './types';

const BASE = '/api/v1/shiprocket';

export const listCountries = () => http.get<CountryList>(`${BASE}/countries`);
export const listZones = (countryId: number) => http.get<ZoneList>(`${BASE}/countries/${countryId}/zones`);
export const getPostcode = (postcode: string) => http.get<PostcodeDetails>(`${BASE}/postcodes/${encodeURIComponent(postcode)}`);
