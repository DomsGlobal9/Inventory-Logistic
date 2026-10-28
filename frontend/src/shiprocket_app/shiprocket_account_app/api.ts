import { http } from '../../core/http';
import type { Discrepancies, Statement, WalletBalance } from './types';

const BASE = '/api/v1/shiprocket/account';

export const getWalletBalance = () => http.get<WalletBalance>(`${BASE}/wallet`);
export const getStatement = (page: number, perPage = 10) => http.get<Statement>(`${BASE}/statement`, { page, per_page: perPage });
export const getDiscrepancies = () => http.get<Discrepancies>(`${BASE}/discrepancies`);
