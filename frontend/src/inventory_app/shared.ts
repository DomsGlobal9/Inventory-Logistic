import { h } from '../core/dom';
import { badge } from '../core/components';
import { listShops } from './api';
import type { ParcelState, ParcelStatus, Shop } from './types';

// Plain words for what the backend calls READY, NEEDS_ATTENTION, OUT_FOR_DELIVERY, ...
export const STATE_WORDS: Record<ParcelState, string> = {
  READY: 'Waiting to book',
  BOOKING: 'Booking…',
  BOOKED: 'Booked',
  NEEDS_ATTENTION: 'Needs attention',
  UNKNOWN: 'Checking with the partner',
  WAITING_FOR_MONEY: 'Waiting for the shop\'s money',
  WAITING_FOR_SCALEEZY: 'Waiting for our recharge',
  WAITING_FOR_COURIER: 'Shop is choosing a courier',
  CANCELLED: 'Cancelled',
};

export const STATUS_WORDS: Record<ParcelStatus, string> = {
  BOOKED: 'Booked',
  PICKED_UP: 'Picked up',
  IN_TRANSIT: 'In transit',
  OUT_FOR_DELIVERY: 'Out for delivery',
  DELIVERED: 'Delivered',
  FAILED_ATTEMPT: 'Delivery attempt failed',
  RTO_INITIATED: 'Returning to the shop',
  RTO_DELIVERED: 'Returned to the shop',
  CANCELLED: 'Cancelled',
  LOST: 'Lost',
};

export const PROVIDER_WORDS: Record<string, string> = { shiprocket: 'Shiprocket', ithink: 'iThink' };

export function stateBadge(state: ParcelState): HTMLElement {
  const kind = state === 'BOOKED' ? 'ok' : state === 'NEEDS_ATTENTION' ? 'off' : 'neutral';
  return badge(STATE_WORDS[state] ?? state, kind);
}

export function statusText(status: ParcelStatus | null): string {
  return status ? STATUS_WORDS[status] ?? status : '—';
}

/** A link that opens in a new tab (labels, tracking pages). */
export const externalLink = (href: string, text: string): HTMLAnchorElement =>
  h('a', { href, target: '_blank', rel: 'noopener noreferrer' }, text);

/**
 * A shop field: type Inventory's clientId, or pick one of the shops we already know.
 * The suggestions load in the background; typing works without them.
 */
export function shopInput(attrs: Record<string, string | boolean> = {}): { input: HTMLInputElement; el: HTMLElement; shops: Promise<Shop[]> } {
  const listId = `shops-${Math.random().toString(36).slice(2, 8)}`;
  const options = h('datalist', { id: listId });
  const input = h('input', { name: 'client_id', list: listId, placeholder: 'Inventory clientId', autocomplete: 'off', ...attrs });
  const shops = listShops()
    .then((rows) => {
      options.replaceChildren(...rows.map((s) => h('option', { value: s.client_id }, s.name ? `${s.name}${s.enabled ? '' : ' (off)'}` : s.enabled ? '' : 'off')));
      return rows;
    })
    .catch(() => [] as Shop[]);
  return { input, el: h('span', {}, input, options), shops };
}
