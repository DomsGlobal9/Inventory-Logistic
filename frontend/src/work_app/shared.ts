import { session } from '../core/session';
import { h } from '../core/dom';
import { badge, errorBox, resultArea } from '../core/components';
import type { AccountId, Owner, WalletRow } from './types';

export const ACCOUNT_NAMES: Record<AccountId, string> = { shiprocket: 'Shiprocket', ithink: 'iThink', bank: 'Our bank' };
export const KIND_NAMES = { shop: 'Shop', boutique: 'Boutique' } as const;

export const walletName = (w: { name: string | null; owners: Owner[]; wallet_id: number }): string => w.name || w.owners.map((o) => o.owner_id).join(', ') || `Wallet ${w.wallet_id}`;
export const walletKind = (w: { owners: Owner[] }): string => w.owners.map((o) => KIND_NAMES[o.kind]).join(' and ') || 'No owner';

/** One number per form that is opened: pressing twice, or a lost answer, still does it once. */
export const requestId = () => crypto.randomUUID();

/** Buttons that change money. Staff do not get them; the server refuses them too. */
export const ownerOnly = <T>(el: () => T): T | null => (session.isOwner() ? el() : null);

/** Tells the menu that something was settled, so its numbers are counted again. */
export const changed = () => window.dispatchEvent(new Event('work-changed'));

export const walletBadge = (w: WalletRow): HTMLElement | null =>
  w.balance_paise - w.held_paise < 0 ? badge('Owes', 'off') : !w.in_use ? badge('Not charged') : w.low ? badge('Low', 'warn') : null;

/** A place on the page that loads by itself and can be loaded again. */
export function live(load: () => Promise<HTMLElement[]>): { el: HTMLElement; reload: () => Promise<void> } {
  const area = resultArea();
  const reload = async () => {
    try {
      area.show(...(await load()));
    } catch (error) {
      area.show(errorBox(error));
    }
  };
  area.show(h('p', { class: 'empty' }, 'Loading…'));
  void reload();
  return { el: area.el, reload };
}
