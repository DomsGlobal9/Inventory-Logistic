import { ask } from '../core/ui';
import { formValues, h, type Child } from '../core/dom';
import {
  alertBox, badge, button, card, dash, errorBox, field, formatDate, keyValues, openModal, resultArea,
  rupees, table, withBusy,
} from '../core/components';
import { row, rows, when } from '../core/ui';
import { pager } from '../core/pagination';
import { bookAgain as bookAgain_, getParcel, listParcels, recordCash } from './api';
import { externalLink, PROVIDER_WORDS, shopInput, STATE_WORDS, stateBadge, statusText } from './shared';
import type { Parcel, ParcelItem, ParcelState } from './types';

const PAGE_SIZE = 25;
const FILTERS: { label: string; state: ParcelState | '' }[] = [
  { label: 'All parcels', state: '' },
  { label: STATE_WORDS.NEEDS_ATTENTION, state: 'NEEDS_ATTENTION' },
  { label: STATE_WORDS.UNKNOWN, state: 'UNKNOWN' },
  { label: STATE_WORDS.WAITING_FOR_MONEY, state: 'WAITING_FOR_MONEY' },
  { label: STATE_WORDS.WAITING_FOR_SCALEEZY, state: 'WAITING_FOR_SCALEEZY' },
  { label: STATE_WORDS.WAITING_FOR_COURIER, state: 'WAITING_FOR_COURIER' },
  { label: STATE_WORDS.READY, state: 'READY' },
  { label: STATE_WORDS.BOOKED, state: 'BOOKED' },
];

const parcelName = (p: Parcel) => p.dispatch_number || p.order_number || p.parcel_id;

// ---------- The list ----------

function renderList(parcels: Parcel[], onOpen: (p: Parcel) => void): HTMLElement {
  return rows(parcels.map((p) => row({
    title: parcelName(p),
    sub: h('span', {}, `${p.client_id}. ${p.awb ? `${p.courier_name ?? PROVIDER_WORDS[p.provider ?? ''] ?? ''}, ${p.awb}` : when(p.received_at)}`, p.problem ? h('div', { class: 'text-off' }, p.problem) : null),
    side: p.state === 'BOOKED' ? badge(statusText(p.status), p.status === 'DELIVERED' ? 'ok' : 'neutral') : stateBadge(p.state),
    sideSub: p.failed_updates ? 'Inventory refused news' : null,
    onOpen: () => onOpen(p),
  })), 'No parcels here. They arrive when a shop presses Packed in Inventory.');
}

// ---------- One parcel ----------

function itemsTable(items: ParcelItem[] = []): HTMLElement {
  return table<ParcelItem>(
    [
      { label: 'Item', value: (i) => h('div', {}, i.name, h('div', { class: 'muted' }, dash(i.sku))), wrap: true },
      { label: 'Units', value: (i) => i.units, align: 'right' },
      { label: 'Price', value: (i) => rupees(i.selling_price), align: 'right' },
      { label: 'HSN', value: (i) => dash(i.hsn_code) },
    ],
    items,
    'No items',
  );
}

// A parcel that needed attention: once its problem is fixed (e.g. the store mapped), book it again.
function bookAgain(p: Parcel, act: (task: () => Promise<Parcel>, done: string) => Promise<void>): HTMLElement {
  const again = button('Book again', {
    icon: 'truck',
    onClick: async (b) => {
      if (!await ask(`Book ${parcelName(p)} again? The delivery partner charges its wallet.`)) return;
      void withBusy(b, () => act(() => bookAgain_(p.parcel_id), 'Booked.'));
    },
  });
  return card('Fix the problem above, then book again', h('div', { class: 'actions' }, again));
}

// Cash on delivery that has reached us: Inventory records it on the order (their note, section 4).
function cashForm(p: Parcel, act: (task: () => Promise<Parcel>, done: string) => Promise<void>): HTMLElement {
  const submit = button('Tell Inventory', { type: 'submit' });
  const form = h(
    'form',
    { class: 'form-row' },
    field('Cash received (₹)', h('input', { name: 'amount', type: 'number', min: 0.01, step: '0.01', required: true })),
    submit,
  );
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const amount = Number(formValues(form).amount);
    void withBusy(submit, () => act(() => recordCash(p.parcel_id, { amount }), 'Inventory has been told.'));
  });
  return card('Cash on delivery', h('p', { class: 'muted' }, 'Enter it once the courier has paid the money to us.'), form);
}

function parcelDetail(p: Parcel, notice: Child, act: (task: () => Promise<Parcel>, done: string) => Promise<void>): HTMLElement {
  const payload = p.payload ?? ({} as NonNullable<Parcel['payload']>);
  const customer = payload.customer;
  const pack = payload.package;
  const cod = payload.payment && payload.payment.method?.toUpperCase() === 'COD' && payload.payment.cod_amount > 0;

  return h(
    'div',
    { class: 'stack' },
    notice,
    p.problem ? alertBox(p.state === 'BOOKED' ? 'warning' : 'error', p.problem) : null,
    p.failed_updates ? alertBox('error', `${p.failed_updates} update(s) were refused by Inventory and will not be resent. See the backend log for the reason.`) : null,
    card(
      'Parcel',
      keyValues([
        ['State', stateBadge(p.state)],
        ['Status', `${statusText(p.status)}${p.status_at ? ` · ${formatDate(p.status_at)}` : ''}`],
        ['Shop', p.client_id],
        ['Order', dash(p.order_number)],
        ['Dispatch', dash(p.dispatch_number)],
        ['Received', formatDate(p.received_at)],
        ['Courier', p.courier_name ? `${p.courier_name} (${PROVIDER_WORDS[p.provider ?? ''] ?? dash(p.provider)})` : '—'],
        ['AWB', p.awb ? (p.tracking_url ? externalLink(p.tracking_url, p.awb) : p.awb) : '—'],
        ['Charge', rupees(p.rate)],
        ['Label', p.label_url ? externalLink(p.label_url, 'Print label') : '—'],
        ['Updates to Inventory', p.pending_updates ? `${p.pending_updates} waiting to be sent` : 'All sent'],
      ]),
    ),
    card(
      'Customer and package',
      keyValues([
        ['Customer', dash(customer?.name)],
        ['Phone', dash(customer?.phone)],
        ['Email', dash(customer?.email)],
        ['Address', dash(customer?.address?.text)],
        ['PIN code', dash(customer?.address?.pincode)],
        ['Payment', cod ? `Cash on delivery: ${rupees(payload.payment!.cod_amount)}` : 'Prepaid'],
        ['Ships from', dash(payload.pickup?.name ?? payload.pickup?.location_id)],
        ['Box', pack ? `${dash(pack.box)} · ${pack.length_cm} × ${pack.breadth_cm} × ${pack.height_cm} cm · ${pack.weight_kg} kg` : '—'],
        ['Packed', `${dash(payload.packed_by)} · ${formatDate(payload.packed_at)}`],
      ]),
      itemsTable(payload.items),
    ),
    p.state === 'NEEDS_ATTENTION' ? bookAgain(p, act) : null,
    p.state === 'BOOKED' && cod ? cashForm(p, act) : null,
    h('details', {}, h('summary', {}, 'What Inventory sent'), h('pre', { class: 'json' }, JSON.stringify(p.payload, null, 2))),
  );
}

function openParcel(parcelId: string, name: string, onChanged: () => void): void {
  openModal(`Parcel ${name}`, () => {
    const body = resultArea();
    const show = (p: Parcel, notice: Child = null) => body.show(parcelDetail(p, notice, act));
    // Run an action, then show the parcel as it is now (the action's errors stay above it).
    const act = async (task: () => Promise<Parcel>, done: string) => {
      try {
        const p = await task();
        show(p, alertBox(p.state === 'NEEDS_ATTENTION' ? 'warning' : 'success', p.state === 'NEEDS_ATTENTION' ? 'Not booked: see the problem below.' : done));
      } catch (error) {
        const fresh = await getParcel(parcelId).catch(() => null);
        if (fresh) show(fresh, errorBox(error));
        else body.error(error);
      }
      onChanged();
    };
    body.loading();
    getParcel(parcelId).then((p) => show(p), (error) => body.error(error));
    return body.el;
  });
}

// ---------- The page ----------

export function renderParcelsPage(): HTMLElement {
  const list = resultArea();
  let state: ParcelState | '' = '';
  let pageNo = 1;

  const shop = shopInput({ 'aria-label': 'Shop' });

  const load = async (to = pageNo) => {
    pageNo = to;
    list.loading();
    try {
      const data = await listParcels({ client_id: shop.input.value.trim() || undefined, state, limit: PAGE_SIZE, offset: (pageNo - 1) * PAGE_SIZE });
      const pages = Math.max(Math.ceil(data.total / PAGE_SIZE), 1);
      list.show(
        renderList(data.parcels, (p) => openParcel(p.parcel_id, parcelName(p), () => void load())),
        pager({ total: data.total, count: data.parcels.length, per_page: PAGE_SIZE, current_page: pageNo, total_pages: pages }, (n) => void load(n), 'parcel'),
      );
    } catch (error) {
      list.error(error);
    }
  };

  shop.input.addEventListener('change', () => void load(1));

  const filter = h('select', { 'aria-label': 'Show' }, ...FILTERS.map((f) => h('option', { value: f.state }, f.label)));
  filter.addEventListener('change', () => { state = filter.value as ParcelState | ''; void load(1); });
  void load();

  return h('div', { class: 'stack' }, h('div', { class: 'form-row' }, field('Show', filter), field('Shop', shop.el)), list.el);
}
