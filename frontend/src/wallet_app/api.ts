import { http } from '../core/http';
import type { CheckReport, CheckoutSuccess, Recharge, RechargeStart, StaffWalletList, Transaction, Wallet } from './types';

const boutique = (id: string) => `/api/v1/boutiques/${encodeURIComponent(id)}/wallet`;
const staff = (id: string) => `/api/v1/staff/wallets/${encodeURIComponent(id)}`;

export const listWallets = () => http.get<StaffWalletList>('/api/v1/staff/wallets');
export const checkWallets = () => http.get<CheckReport>('/api/v1/staff/wallets/check');
export const getWallet = (id: string) => http.get<Wallet>(boutique(id));
export const listTransactions = (id: string, limit = 200) => http.get<Transaction[]>(`${boutique(id)}/transactions`, { limit });
export const listRecharges = (id: string) => http.get<Recharge[]>(`${boutique(id)}/recharges`);

export const startRecharge = (id: string, amount: number, by: string) =>
  http.post<RechargeStart>(`${boutique(id)}/recharges`, { amount, by });
export const verifyRecharge = (id: string, rechargeId: number, result: CheckoutSuccess) =>
  http.post<Recharge>(`${boutique(id)}/recharges/${rechargeId}/verify`, result);
export const syncRecharge = (id: string, rechargeId: number) => http.post<Recharge>(`${boutique(id)}/recharges/${rechargeId}/sync`);

export const setCharging = (id: string, enabled: boolean, by: string) => http.put<Wallet>(`${staff(id)}/enabled`, { enabled, by });
export const addAdjustment = (id: string, amount: number, reason: string, by: string) =>
  http.post<Transaction>(`${staff(id)}/adjustments`, { amount, reason, by });
