// Addresses boutiques want their parcels collected from. A couriers' account keeps an address for good, so staff look first.
import { h } from '../core/dom';
import { badge, button, openModal, withBusy } from '../core/components';
import { choice, openForm, plain, row, rows, toast, when } from '../core/ui';
import { changed, live } from './shared';
import { approvePickup, listPickups, refreshPickup, rejectPickup, retryPickup } from './api';
import type { Pickup, PickupStatus } from './types';

const PARTNERS: Record<string, string> = { shiprocket: 'Shiprocket', ithink: 'iThink' };
const STATES: Record<PickupStatus, () => HTMLElement> = {
  PENDING_APPROVAL: () => badge('To approve', 'warn'), VERIFYING: () => badge('Couriers are checking'), READY: () => badge('Ready', 'ok'), REJECTED: () => badge('Refused', 'off'), RETIRED: () => badge('Not used any more'),
};

export function openPickup(p: Pickup, done: () => void): void {
  openModal(p.boutique_name ?? p.boutique_id, (close) => {
    const act = (label: string, work: () => Promise<Pickup>, said: (after: Pickup) => string, secondary = false) =>
      button(label, { variant: secondary ? 'secondary' : 'primary', onClick: (b) => void withBusy(b, async () => {
        try {
          toast(said(await work()));
          close();
          done();
        } catch (error) {
          toast(plain(error), 'off');
        }
      }) });
    const after = (x: Pickup) => (x.status === 'READY' ? 'Ready: parcels can be collected here.' : x.problem ? 'Approved, but a courier has a problem with it. Open it to see.' : 'Approved. The couriers are checking it.');
    return h('div', { class: 'stack' },
      h('dl', { class: 'kv' }, h('dt', {}, 'State'), h('dd', {}, STATES[p.status]()), h('dt', {}, 'Address'), h('dd', {}, [p.address, p.address_2, p.city, p.state, p.pincode].filter(Boolean).join(', ')), h('dt', {}, 'Ask for'), h('dd', {}, p.contact_name), h('dt', {}, 'Phone'), h('dd', {}, p.phone), h('dt', {}, 'Email'), h('dd', {}, p.email), h('dt', {}, 'Sent'), h('dd', {}, when(p.created_at)),
        ...(p.status === 'PENDING_APPROVAL' ? [] : Object.entries(p.partners).flatMap(([id, s]) => [h('dt', {}, PARTNERS[id] ?? id), h('dd', {}, s.ready ? badge('Ready', 'ok') : badge('Not ready', 'warn'), s.detail ? h('div', { class: 'muted' }, s.detail) : null)])),
        ...(p.problem ? [h('dt', {}, 'Problem'), h('dd', {}, p.problem)] : []), ...(p.reject_reason ? [h('dt', {}, 'Refused because'), h('dd', {}, p.reject_reason)] : [])),
      p.status === 'PENDING_APPROVAL' ? h('p', { class: 'muted' }, 'Approving registers it with both couriers. They keep it for good, so check the phone number and PIN code.') : null,
      h('div', { class: 'modal-actions' },
        p.status === 'PENDING_APPROVAL' ? act('Approve', () => approvePickup(p.id), after) : null,
        p.status === 'PENDING_APPROVAL' || (p.status === 'VERIFYING' && p.problem) ? button('Refuse', { variant: 'secondary', onClick: () => { close(); openForm({ title: 'Refuse this address', fields: [{ name: 'reason', label: 'Why', hint: 'The boutique sees this and can send it again.' }], submit: 'Refuse', danger: true, save: async (v) => { await rejectPickup(p.id, v.reason); return 'Refused.'; } }, done); } }) : null,
        p.status === 'VERIFYING' && p.problem ? act('Try again', () => retryPickup(p.id), after) : null,
        p.status === 'VERIFYING' ? act('Ask the couriers again', () => refreshPickup(p.id), (x) => (x.status === 'READY' ? 'Ready now.' : 'Still being checked.'), true) : null));
  }, 'sm');
}

export function renderPickupsPage(): HTMLElement {
  let status: PickupStatus | '' = 'PENDING_APPROVAL';
  const view = live(async () => [rows((await listPickups(status || undefined)).pickups.map((p) => row({ title: p.boutique_name ?? p.boutique_id, sub: `${p.address}, ${p.city} ${p.pincode}`, sideSub: STATES[p.status](), onOpen: () => openPickup(p, () => { void view.reload(); changed(); }) })),
    status === 'PENDING_APPROVAL' ? 'No address waits for you.' : 'No addresses here.')]);
  const filter = choice([{ value: 'PENDING_APPROVAL', label: 'To approve' }, { value: 'VERIFYING', label: 'Being checked' }, { value: 'READY', label: 'Ready' }, { value: '', label: 'All' }], status, 'Show', (v) => { status = v as PickupStatus; void view.reload(); });
  return h('div', { class: 'stack' }, filter.el, view.el);
}
