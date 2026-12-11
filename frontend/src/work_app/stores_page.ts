// Where couriers collect a shop's parcels. Addresses register themselves; staff see what a person has to do.
import { h } from '../core/dom';
import { badge, button, openModal, withBusy } from '../core/components';
import { choice, openForm, plain, row, rows, toast, when } from '../core/ui';
import { changed, live } from './shared';
import { askShop, listStores, phoneVerified, refreshStore, retryStore } from './api';
import type { ShopStore, StoresShown } from './types';

const PARTNERS: Record<string, string> = { shiprocket: 'Shiprocket', ithink: 'iThink' };

function state(s: ShopStore): HTMLElement {
  if (s.status === 'READY') return s.todo ? badge('Ready, one thing to do', 'warn') : badge('Ready', 'ok');
  return s.ask_shop ? badge('Waiting for the shop') : s.todo ? badge('Needs you', 'warn') : badge('Couriers are checking');
}
const title = (s: ShopStore) => `${s.shop_name ?? s.client_id}, ${s.name ?? s.location_id}`;

function openStore(s: ShopStore, on: boolean, done: () => void): void {
  openModal(title(s), (close) => {
    const act = (label: string, work: () => Promise<ShopStore>, said: (after: ShopStore) => string, main = true) =>
      button(label, { variant: main ? 'primary' : 'secondary', onClick: (b) => void withBusy(b, async () => {
        try {
          toast(said(await work()));
          close();
          done();
        } catch (error) {
          toast(plain(error), 'off');
        }
      }) });
    const after = (x: ShopStore) => (x.status === 'READY' ? 'Ready: couriers can collect here.' : x.todo ? 'Still not complete. Open it to see what is left.' : 'Sent. The couriers are checking it.');
    const city = s.problem?.includes('iThink has no');
    return h('div', { class: 'stack' },
      s.todo ? h('p', {}, s.todo) : null,
      h('dl', { class: 'kv' }, h('dt', {}, 'State'), h('dd', {}, state(s)), h('dt', {}, 'Address'), h('dd', {}, [s.address, s.address_2, s.city, s.state, s.pincode].filter(Boolean).join(', ')),
        h('dt', {}, 'Ask for'), h('dd', {}, s.contact_name), h('dt', {}, 'Phone'), h('dd', {}, s.phone), h('dt', {}, 'Email'), h('dd', {}, s.email), h('dt', {}, 'Since'), h('dd', {}, when(s.created_at)),
        ...Object.entries(s.partners).flatMap(([id, p]) => [h('dt', {}, PARTNERS[id] ?? id), h('dd', {}, p.ready ? badge('Ready', 'ok') : badge('Not ready', 'warn'), p.detail ? h('div', { class: 'muted' }, p.detail) : null)]),
        ...(s.by_hand ? [h('dt', {}, 'Linked'), h('dd', {}, 'By hand')] : []), ...(s.ask_shop ? [h('dt', {}, 'The shop was asked'), h('dd', {}, s.ask_shop)] : [])),
      h('div', { class: 'modal-actions' },
        s.phone_unverified && !s.ask_shop ? act('Phone is verified', () => phoneVerified(s.id), after) : null,
        on && s.can_retry && !city ? act('Try again', () => retryStore(s.id), after, !s.phone_unverified) : null,
        on && s.can_retry && city ? button('Choose the city', { variant: s.phone_unverified ? 'secondary' : 'primary', onClick: () => { close(); openCity(s, done); } }) : null,
        s.status !== 'READY' && !s.ask_shop ? button('Ask the shop', { variant: 'secondary', onClick: () => { close(); openAsk(s, done); } }) : null,
        on && !s.todo && !s.by_hand && !s.ask_shop && Object.values(s.partners).some((p) => p.reference && !p.ready) ? act('Check now', () => refreshStore(s.id), (x) => (x.status === 'READY' ? 'Ready now.' : 'Still being checked.'), false) : null));
  }, 'sm');
}

function openAsk(s: ShopStore, done: () => void): void {
  openForm({
    title: 'Ask the shop to correct it',
    fields: [{ name: 'reason', label: 'What is wrong', hint: 'The shop reads this. Its correction goes to the couriers by itself.' }],
    submit: 'Send',
    save: async (v) => { await askShop(s.id, v.reason); return 'The shop can see it now.'; },
  }, done);
}

function openCity(s: ShopStore, done: () => void): void {
  openForm({
    title: "iThink's city for this address",
    intro: `iThink has no city called ${s.city}. Its own numbers are on Couriers, iThink, Warehouses.`,
    fields: [{ name: 'state', label: 'State number', kind: 'number' }, { name: 'city', label: 'City number', kind: 'number' }],
    submit: 'Register it',
    save: async (v) => { await retryStore(s.id, Number(v.state), Number(v.city)); return 'Sent to iThink.'; },
  }, done);
}

export function renderStoreAddressesPage(): HTMLElement {
  let show: StoresShown = 'todo';
  const view = live(async () => {
    const { stores, registration_on } = await listStores(show);
    return [
      ...(registration_on ? [] : [h('p', { class: 'muted' }, 'New addresses are only kept: registering them by itself is switched off on this server.')]),
      rows(stores.map((s) => row({ title: title(s), sub: s.todo && show === 'todo' ? s.todo : `${s.address}, ${s.city} ${s.pincode}`, sideSub: state(s), onOpen: () => openStore(s, registration_on, () => { void view.reload(); changed(); }) })),
        show === 'todo' ? 'No store needs you.' : 'No stores here.'),
    ];
  });
  const filter = choice([{ value: 'todo', label: 'Needs you' }, { value: 'waiting', label: 'Being checked' }, { value: 'ready', label: 'Ready' }, { value: 'all', label: 'All' }], show, 'Show', (v) => { show = v as StoresShown; void view.reload(); });
  return h('div', { class: 'stack' }, filter.el, view.el);
}
