import { http } from '../core/http';
import type { StaffWalletList } from './types';

/** Every boutique we know, with or without a wallet. The rest of the wallet calls are in work_app/api.ts. */
export const listWallets = () => http.get<StaffWalletList>('/api/v1/staff/wallets');
