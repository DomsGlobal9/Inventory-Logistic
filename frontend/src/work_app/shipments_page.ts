// Every boutique's shipments. (Shops' parcels are on the page beside this one.)
import { h } from '../core/dom';
import { badge, openModal } from '../core/components';
import { choice, row, rows, when } from '../core/ui';
import { icon } from '../core/layout/icons';
import { live } from './shared';
import { listShipments } from './api';
import type { Shipment } from './types';

const WORDS: Record<string, string> = {
  BOOKING: 'Being booked', BOOKED: 'Booked', PICKED_UP: 'Collected', IN_TRANSIT: 'On the way', OUT_FOR_DELIVERY: 'Out for delivery', DELIVERED: 'Delivered', FAILED_ATTEMPT: 'Delivery failed',
  RTO_INITIATED: 'Coming back', RTO_DELIVERED: 'Came back', CANCELLED: 'Cancelled', LOST: 'Lost', FAILED: 'Not booked', NOT_BOOKED: 'Not booked', UNKNOWN: 'Asking the courier',
};
const GROUPS: Record<string, string[]> = { moving: ['BOOKED', 'PICKED_UP', 'IN_TRANSIT', 'OUT_FOR_DELIVERY'], trouble: ['UNKNOWN', 'FAILED', 'NOT_BOOKED', 'FAILED_ATTEMPT', 'LOST', 'RTO_INITIATED', 'RTO_DELIVERED'], delivered: ['DELIVERED'] };
const PARTNERS: Record<string, string> = { shiprocket: 'Shiprocket', ithink: 'iThink' };
const state = (s: Shipment) => badge(WORDS[s.status] ?? s.status, s.status === 'DELIVERED' ? 'ok' : GROUPS.trouble.includes(s.status) ? 'off' : 'neutral');
const money = (n: number | null) => (n === null ? '—' : `₹${n.toLocaleString('en-IN')}`);

function openShipment(s: Shipment): void {
  const link = (href: string, text: string) => h('a', { class: 'btn btn-secondary', href, target: '_blank', rel: 'noopener noreferrer' }, text);
  openModal(`Order ${s.order_number}`, () => h('div', { class: 'stack' },
    h('dl', { class: 'kv' }, h('dt', {}, 'State'), h('dd', {}, state(s)), h('dt', {}, 'Boutique'), h('dd', {}, s.boutique_name ?? s.boutique_id), h('dt', {}, 'Courier'), h('dd', {}, `${s.courier_name ?? '—'} (${PARTNERS[s.provider] ?? s.provider})`), h('dt', {}, 'Tracking number'), h('dd', {}, s.awb ?? '—'),
      h('dt', {}, 'Price'), h('dd', {}, money(s.rate)), h('dt', {}, 'Payment'), h('dd', {}, s.cod_amount > 0 ? `Cash on delivery, ${money(s.cod_amount)}` : 'Paid'), h('dt', {}, 'Last news'), h('dd', {}, s.status_at ? `${when(s.status_at)}${s.status_text ? `, ${s.status_text}` : ''}` : '—'), ...(s.problem ? [h('dt', {}, 'Problem'), h('dd', {}, s.problem)] : [])),
    s.label_url || s.partner_tracking_url ? h('div', { class: 'modal-actions' }, s.label_url ? link(s.label_url, 'Label') : null, s.partner_tracking_url ? link(s.partner_tracking_url, 'Track') : null) : null), 'sm');
}

export function renderShipmentsPage(): HTMLElement {
  let show = 'all';
  let find = '';
  const view = live(async () => {
    const seen = (await listShipments({})).shipments.filter((s) => (show === 'all' || GROUPS[show].includes(s.status)) && `${s.order_number} ${s.awb ?? ''} ${s.boutique_name ?? ''}`.toLowerCase().includes(find));
    return [rows(seen.map((s) => row({ title: s.order_number, sub: `${s.boutique_name ?? s.boutique_id}. ${when(s.created_at)}`, side: s.courier_name ?? '', sideSub: state(s), onOpen: () => openShipment(s) })), find || show !== 'all' ? 'Nothing matches.' : 'No boutique has sent anything yet.')];
  });
  const search = h('input', { type: 'search', placeholder: 'Order, tracking number, boutique', 'aria-label': 'Order, tracking number, boutique' });
  search.addEventListener('input', () => { find = search.value.trim().toLowerCase(); void view.reload(); });
  const filter = choice([{ value: 'all', label: 'All' }, { value: 'moving', label: 'On the way' }, { value: 'trouble', label: 'Trouble' }, { value: 'delivered', label: 'Delivered' }], show, 'Show', (v) => { show = v; void view.reload(); });
  return h('div', { class: 'stack' }, h('div', { class: 'toolbar' }, filter.el, h('div', { class: 'search' }, icon('search', 16), search)), view.el);
}
