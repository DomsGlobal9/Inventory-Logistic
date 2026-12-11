import { http } from '../core/http';
import type { Recharge, RechargeStart, CheckoutSuccess, CheckReport } from '../wallet_app/types';
import type {
  Account, AccountId, CodEntry, CodImport, CodRow, Entry, Issue, MoneySettings, Owner, Payment, PaymentState, Pickup, PickupStatus, Safety,
  SettingsAnswer, Shipment, ShopStore, StoresShown, WalletRow, Weight, WeightState,
} from './types';

const M = '/api/v1/staff/money';
const seg = encodeURIComponent;
const by = 'staff'; // the server writes who is signed in instead

// ---------- Wallets ----------
export const listWallets = () => http.get<{ wallets: WalletRow[]; safety: Safety }>(`${M}/wallets`);
export const openWallet = (owner: Owner) => http.put<WalletRow>(`${M}/wallets/by-owner`, owner);
export const statement = (id: number, before?: number) => http.get<{ entries: Entry[]; next_before: number | null }>(`${M}/wallets/${id}/entries`, { before, limit: 30 });
export const changeWallet = (id: number, changes: Partial<{ name: string; enforced: boolean | null; extra_limit_paise: number | null; low_balance_paise: number | null; cod_set_off_agreed: boolean }>) =>
  http.patch<WalletRow>(`${M}/wallets/${id}`, { ...changes, by });
export const addPayment = (id: number, amount_paise: number, utr: string, method: string) => http.post<Payment>(`${M}/wallets/${id}/recharges`, { amount_paise, utr, method, by });
export const correct = (id: number, amount_paise: number, reason: string, request_id: string) => http.post(`${M}/wallets/${id}/corrections`, { amount_paise, reason, request_id, by });
export const moveMoney = (id: number, to_wallet_id: number, amount_paise: number, reason: string, request_id: string) =>
  http.post(`${M}/wallets/${id}/move`, { to_wallet_id, amount_paise, reason, request_id, by });
export const settleWallet = (id: number, reason: string, request_id: string) => http.post(`${M}/wallets/${id}/settle`, { reason, request_id, by });
export const shareWallet = (id: number, owner: Owner) => http.post(`${M}/wallets/${id}/owners`, owner);
export const addMargin = (wallet_id: number | null, margin_paise: number, starts_at?: string) => http.post(`${M}/margins`, { wallet_id, margin_paise, starts_at, by });
export const checkBooks = () => http.get<CheckReport>('/api/v1/staff/wallets/check');

// ---------- Paying online for a shop or a boutique ----------
const online = (o: Owner) => `${o.kind === 'shop' ? `/api/v1/inventory/shops/${seg(o.owner_id)}` : `/api/v1/boutiques/${seg(o.owner_id)}`}/wallet/recharges`;
export const onlineState = (o: Owner) =>
  http.get<{ recharge_enabled: boolean; recharge_mode: string | null; recharge_message: string | null }>(online(o).replace(/\/recharges$/, ''));
export const listOnline = (o: Owner) => http.get<Recharge[]>(online(o));
export const startOnline = (o: Owner, amount: number) => http.post<RechargeStart>(online(o), { amount, by });
export const verifyOnline = (o: Owner, id: number, result: CheckoutSuccess) => http.post<Recharge>(`${online(o)}/${id}/verify`, result);
export const checkOnline = (o: Owner, id: number) => http.post<Recharge>(`${online(o)}/${id}/sync`);

// ---------- Payments said to be made ----------
export const listPayments = (state?: PaymentState) => http.get<Payment[]>(`${M}/recharges`, { state });
export const confirmPayment = (id: number, amount_paise: number) => http.post<Payment>(`${M}/recharges/${id}/confirm`, { amount_paise, by });
export const rejectPayment = (id: number, reason: string) => http.post<Payment>(`${M}/recharges/${id}/reject`, { reason, by });
export const reversePayment = (id: number, reason: string) => http.post<Payment>(`${M}/recharges/${id}/reverse`, { reason, by });

// ---------- One parcel's money ----------
export type Ref = { kind: 'parcel' | 'shipment'; id: string };
export const refundPart = (r: Ref, amount_paise: number, reason: string, request_id: string) => http.post(`${M}/${r.kind}/${seg(r.id)}/refund`, { amount_paise, reason, request_id, by });
export const chargeWeight = (r: Ref, cost_paise: number, charged_kg: string, packed_kg: string | undefined, proof_url: string) =>
  http.post<Weight>(`${M}/${r.kind}/${seg(r.id)}/weight-charge`, { cost_paise, charged_kg, packed_kg, proof_url, by });
export const claimPaid = (r: Ref, amount_paise: number, note?: string) => http.post(`${M}/${r.kind}/${seg(r.id)}/claim-paid`, { amount_paise, note, by });
export const listWeights = (state?: WeightState) => http.get<Weight[]>(`${M}/weight-charges`, { state });
export const decideWeight = (id: number, won: boolean, note?: string) => http.post<Weight>(`${M}/weight-charges/${id}/decide`, { won, note, by });
export const decideBooking = (parcel: string, booked: boolean, awb?: string, courier_name?: string) => http.post(`${M}/parcels/${seg(parcel)}/decide`, { booked, awb, courier_name, by });
export const approveExtra = (parcel: string) => http.post(`${M}/parcels/${seg(parcel)}/approve-extra`, { by });

// ---------- Problems and our own accounts ----------
export const listIssues = (state: 'OPEN' | 'CLOSED' = 'OPEN') => http.get<Issue[]>(`${M}/issues`, { state });
export const closeIssue = (id: number, note?: string) => http.post<Issue>(`${M}/issues/${id}/close`, { note, by });
export const listAccounts = () => http.get<Account[]>(`${M}/accounts`);
export const setBalance = (a: AccountId, balance_paise: number) => http.post<Account[]>(`${M}/accounts/${a}/balance`, { balance_paise, by });
export const weRecharged = (a: AccountId, amount_paise: number) => http.post<Account[]>(`${M}/accounts/${a}/recharge`, { amount_paise, by });

// ---------- Cash on delivery ----------
export const listCod = () => http.get<CodRow[]>(`${M}/cod`);
export const codEntries = (wallet: number) => http.get<CodEntry[]>(`${M}/cod/${wallet}/entries`);
export const payOut = (wallet: number, amount_paise: number, set_off_paise: number, bank_ref: string) => http.post(`${M}/cod/${wallet}/payouts`, { amount_paise, set_off_paise, bank_ref, by });
export const importCod = (day: string) => http.post<CodImport>(`${M}/cod/import/${day}`, { by });

// ---------- Settings ----------
export const getSettings = () => http.get<SettingsAnswer>(`${M}/settings`);
export const saveSettings = (changes: Partial<MoneySettings>) => http.put<MoneySettings>(`${M}/settings`, { ...changes, by });

// ---------- Boutiques ----------
export const listPickups = (status?: PickupStatus) => http.get<{ total: number; pickups: Pickup[] }>('/api/v1/staff/pickups', { status });
export const approvePickup = (id: number, ids: { ithink_state_id?: number; ithink_city_id?: number } = {}) => http.post<Pickup>(`/api/v1/staff/pickups/${id}/approve`, { ...ids, by });
export const rejectPickup = (id: number, reason: string) => http.post<Pickup>(`/api/v1/staff/pickups/${id}/reject`, { reason, by });
export const retryPickup = (id: number) => http.post<Pickup>(`/api/v1/staff/pickups/${id}/retry`, {});
export const refreshPickup = (id: number) => http.post<Pickup>(`/api/v1/staff/pickups/${id}/refresh`);

// ---------- Shops' stores ----------
const STORES = '/api/v1/staff/stores';
export const listStores = (show: StoresShown) => http.get<{ registration_on: boolean; stores: ShopStore[] }>(STORES, { show });
export const retryStore = (id: number, ithink_state_id?: number, ithink_city_id?: number) => http.post<ShopStore>(`${STORES}/${id}/retry`, { ithink_state_id, ithink_city_id, by });
export const refreshStore = (id: number) => http.post<ShopStore>(`${STORES}/${id}/refresh`, { by });
export const phoneVerified = (id: number) => http.post<ShopStore>(`${STORES}/${id}/phone-verified`, { by });
export const askShop = (id: number, reason: string) => http.post<ShopStore>(`${STORES}/${id}/ask-shop`, { reason, by });
export const listShipments = (q: { status?: string; boutique_id?: string }) => http.get<{ total: number; shipments: Shipment[] }>('/api/v1/staff/shipments', q);
