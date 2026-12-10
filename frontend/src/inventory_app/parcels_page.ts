import { formValues, h, type Child } from '../core/dom';
import {
  alertBox, badge, button, card, dash, errorBox, field, formatDate, iconButton, keyValues, openModal, page, panel, resultArea,
  rupees, table, viewButton, withBusy,
} from '../core/components';
import { pager } from '../core/pagination';
import { bookAgain as bookAgain_, getParcel, listParcels, recordCash } from './api';
import { externalLink, PROVIDER_WORDS, shopInput, STATE_WORDS, stateBadge, statusText } from './shared';
import type { Parcel, ParcelItem, ParcelState } from './types';

const PAGE_SIZE = 25;
const FILTERS: { label: string; state: ParcelState | '' }[] = [
  { label: 'All', state: '' },
  { label: STATE_WORDS.NEEDS_ATTENTION, state: 'NEEDS_ATTENTION' },
  { label: STATE_WORDS.UNKNOWN, state: 'UNKNOWN' },
  { label: STATE_WORDS.WAITING_FOR_MONEY, state: 'WAITING_FOR_MONEY' },
  { label: STATE_WORDS.WAITING_FOR_SCALEEZY, state: 'WAITING_FOR_SCALEEZY' },
  { label: STATE_WORDS.READY, state: 'READY' },
  { label: STATE_WORDS.BOOKED, state: 'BOOKED' },
];

const parcelName = (p: Parcel) => p.dispatch_number || p.order_number || p.parcel_id;

// ---------- The list ----------

function renderList(parcels: Parcel[], onOpen: (p: Parcel) => void): HTMLElement {
  return table<Parcel>(
    [
      {
        label: 'Parcel',
        value: (p) => h('div', {}, h('strong', {}, parcelName(p)), h('div', { class: 'muted' }, `${dash(p.order_number)} · ${formatDate(p.received_at)}`)),
      },
      { label: 'Shop', value: (p) => p.client_id },
      {
        label: 'State',
        wrap: true,
        value: (p) => h('div', {}, stateBadge(p.state), p.problem ? h('div', { class: 'muted' }, p.problem) : null),
      },
      {
        label: 'Courier',
        value: (p) => (p.awb ? h('div', {}, dash(p.courier_name), h('div', { class: 'muted' }, `${PROVIDER_WORDS[p.provider ?? ''] ?? dash(p.provider)} · AWB ${p.awb}`)) : '—'),
      },
      { label: 'Status', value: (p) => h('div', {}, statusText(p.status), p.status_at ? h('div', { class: 'muted' }, formatDate(p.status_at)) : null) },
      {
        label: 'Told Inventory',
        value: (p) =>
          p.failed_updates
            ? badge(`${p.failed_updates} refused`, 'off')
            : p.pending_updates
              ? badge(`${p.pending_updates} waiting`)
              : p.status
                ? badge('Up to date', 'ok')
                : '—',
      },
      { label: '', value: (p) => viewButton(() => onOpen(p)) },
    ],
    parcels,
    'No parcels yet. They arrive here when a shop presses Packed in Inventory.',
  );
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
    onClick: (b) => {
      if (!confirm(`Book ${parcelName(p)} again? The delivery partner charges its wallet.`)) return;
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

function openParcel(parcelId: string, onChanged: () => void): void {
  openModal(`Parcel ${parcelId}`, () => {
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
  const notice = resultArea();
  const list = resultArea();
  const count = badge('…');
  let state: ParcelState | '' = '';
  let pageNo = 1;

  const shop = shopInput({ 'aria-label': 'Shop' });

  const load = async (to = pageNo) => {
    pageNo = to;
    list.loading();
    try {
      const data = await listParcels({ client_id: shop.input.value.trim() || undefined, state, limit: PAGE_SIZE, offset: (pageNo - 1) * PAGE_SIZE });
      count.textContent = String(data.total);
      const pages = Math.max(Math.ceil(data.total / PAGE_SIZE), 1);
      list.show(
        renderList(data.parcels, (p) => openParcel(p.parcel_id, () => void load())),
        pager({ total: data.total, count: data.parcels.length, per_page: PAGE_SIZE, current_page: pageNo, total_pages: pages }, (n) => void load(n), 'parcel'),
      );
    } catch (error) {
      count.textContent = '—';
      list.error(error);
    }
  };

  const segments = FILTERS.map((f) => {
    const b = h('button', { type: 'button', class: 'segment', 'aria-pressed': String(f.state === state) }, f.label);
    b.addEventListener('click', () => {
      state = f.state;
      segments.forEach((s, i) => s.setAttribute('aria-pressed', String(FILTERS[i].state === state)));
      void load(1);
    });
    return b;
  });
  shop.input.addEventListener('change', () => void load(1));

  const refresh = iconButton('refresh', 'Refresh', { onClick: (b) => withBusy(b, () => load()) });
  void load();

  return page(
    'Inventory parcels',
    panel(
      'Parcels',
      [count, refresh],
      h('div', { class: 'toolbar' }, h('div', { class: 'segmented', role: 'group', 'aria-label': 'Show' }, ...segments), field('Shop', shop.el)),
      notice.el,
      list.el,
    ),
  );
}
