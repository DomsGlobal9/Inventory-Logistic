import { http, type Query } from '../../core/http';
import type { PincodeCheck, ZoneRates } from './types';

export const checkPincode = (pincode: string) => http.get<PincodeCheck>(`/api/v1/ithink/pincode/${pincode}`);
export const getZoneRates = (query: Query) => http.get<ZoneRates>('/api/v1/ithink/rates/zones', query);
