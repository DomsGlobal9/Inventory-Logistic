import { http } from '../../core/http';
import type { RemittanceDetails, RemittanceList } from './types';

const BASE = '/api/v1/ithink/remittances';

export const listRemittances = (date: string) => http.get<RemittanceList>(BASE, { date });
export const getRemittanceDetails = (date: string) => http.get<RemittanceDetails>(`${BASE}/details`, { date });
