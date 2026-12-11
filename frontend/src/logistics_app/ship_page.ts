import { ask } from '../core/ui';
import { h, formValues } from '../core/dom';
import { badge, button, card, dash, errorBox, field, keyValues, openModal, page, resultArea, rupees, table, withBusy } from '../core/components';
import { getPincodeDetails } from '../pincode_app/api';
import { listWarehouses } from '../ithink_app/ithink_warehouse_app/api';
import { listPickupLocations } from '../shiprocket_app/shiprocket_pickup_app/api';
import { itemRow, readItems } from '../shiprocket_app/shiprocket_orders_app/order_form';
import { bookShipment, getQuotes } from './api';
import type { BookShipmentResult, BookShipmentRequest, ProviderResult, Quote, QuoteResponse } from './types';

const PARTNER_NAMES: Record<string, string> = { shiprocket: 'Shiprocket', ithink: 'iThink' };
const partner = (code: string) => PARTNER_NAMES[code] ?? code;
const same = (a: Quote | null, b: Quote) => !!a && a.provider === b.provider && a.courier_id === b.courier_id;

type Attrs = Record<string, string | number | boolean>;
const input = (name: string, attrs: Attrs = {}) => h('input', { name, ...attrs });
const required = (name: string, attrs: Attrs = {}) => input(name, { required: true, ...attrs });
const num = (name: string, attrs: Attrs = {}) => required(name, { type: 'number', min: 0, step: '0.01', ...attrs });

const SAMPLE: Record<string, string> = {
  'c.name': 'Ananya Rao', 'c.phone': '9876543210', 'c.email': 'ananya.rao@gmail.com',
  'c.address': 'Flat 402, Lake View Apartments', 'c.address_2': 'Near Indiranagar Metro',
  'c.pincode': '560038', 'c.city': 'Bengaluru', 'c.state': 'Karnataka',
  weight: '0.8', length: '30', breadth: '25', height: '5', hsn_code: '5007', reseller_name: 'Scaleezy Boutique',
};
const SAMPLE_ITEMS = [
  { name: 'Silk Saree - Maroon', units: 1, selling_price: 1 },
  { name: 'Cotton Kurti - Indigo', units: 2, selling_price: 1 },
];

/** Order → check couriers (both partners, by PIN code) → pick one → book. */
export function renderShipPage(): HTMLElement {
  const items = h('div', { class: 'stack' });
  const total = h('strong', {}, rupees(0));
  const recalc = () => (total.textContent = rupees(readItems(items).reduce((sum, i) => sum + (i.units || 0) * (i.selling_price || 0), 0)));
  const addItem = (item?: Parameters<typeof itemRow>[1]) => items.append(itemRow(recalc, item));
  addItem();

  // Pickup: the Shiprocket location gives the pickup PIN; iThink needs its own warehouse ID.
  const pickupSelect = h('select', { name: 'shiprocket_location' }, h('option', { value: '' }, 'Loading…'));
  const pickupPin = required('pickup_postcode', { pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, placeholder: '500001' });
  const pins = new Map<string, string>();
  listPickupLocations()
    .then((d) => {
      pickupSelect.replaceChildren(
        h('option', { value: '' }, 'Not on Shiprocket'),
        ...d.pickup_locations.map((p) => {
          pins.set(p.pickup_location ?? '', p.pin_code ?? '');
          return h('option', { value: p.pickup_location ?? '' }, `${p.pickup_location} · ${p.pin_code ?? ''}`);
        }),
      );
      const primary = d.pickup_locations.find((p) => p.is_primary_location) ?? d.pickup_locations[0];
      if (primary?.pickup_location) {
        pickupSelect.value = primary.pickup_location;
        pickupPin.value = primary.pin_code ?? '';
      }
    })
    .catch(() => pickupSelect.replaceChildren(h('option', { value: '' }, 'Could not load Shiprocket locations')));

  // iThink warehouses of the account; only approved ones can be booked from.
  const warehouseSelect = h('select', { name: 'ithink_warehouse_id' }, h('option', { value: '' }, 'Loading…'));
  listWarehouses(1, 100)
    .then((d) => {
      const approved = (s: string | null) => (s ?? '').toLowerCase() === 'approved';
      warehouseSelect.replaceChildren(
        h('option', { value: '' }, 'Not on iThink'),
        ...d.warehouses.map((w) =>
          h('option', { value: w.id ?? '', disabled: !approved(w.status) }, `${w.company_name} · ${w.pincode ?? ''} · #${w.id}${approved(w.status) ? '' : ` (${w.status})`}`),
        ),
      );
      const first = d.warehouses.find((w) => approved(w.status));
      if (first?.id) warehouseSelect.value = String(first.id);
    })
    .catch(() => warehouseSelect.replaceChildren(h('option', { value: '' }, 'Could not load iThink warehouses')));
  pickupSelect.addEventListener('change', () => {
    if (pins.get(pickupSelect.value)) pickupPin.value = pins.get(pickupSelect.value)!;
  });

  const custPin = required('c.pincode', { pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, placeholder: '560038' });
  const city = required('c.city', { maxlength: 30 });
  const state = required('c.state');
  custPin.addEventListener('change', async () => {
    if (!/^\d{6}$/.test(custPin.value)) return;
    try {
      const d = await getPincodeDetails(custPin.value, 'internal');
      if (!city.value) city.value = (d.district ?? '').slice(0, 30);
      if (!state.value) state.value = d.state ?? '';
    } catch {
      // Unknown PIN: typed manually.
    }
  });

  const checkButton = button('Check couriers', { icon: 'search', type: 'submit' });
  const sampleButton = button('Fill sample', { icon: 'zap', variant: 'secondary' });
  const form = h(
    'form',
    { class: 'stack' },
    h(
      'fieldset',
      {},
      h('legend', {}, 'Order & pickup'),
      h(
        'div',
        { class: 'form-grid' },
        field('Order number', required('order_number', { maxlength: 50, placeholder: 'SCZ-1001' })),
        field('Payment', h('select', { name: 'payment' }, h('option', { value: 'prepaid' }, 'Prepaid'), h('option', { value: 'cod' }, 'Cash on Delivery'))),
        field('Shiprocket pickup', pickupSelect),
        field('iThink warehouse', warehouseSelect),
        field('Pickup PIN code', pickupPin),
        field('Sender name on label', input('reseller_name', { placeholder: 'Optional' })),
      ),
    ),
    h(
      'fieldset',
      {},
      h('legend', {}, 'Customer'),
      h(
        'div',
        { class: 'form-grid' },
        field('Name', required('c.name')),
        field('Phone', required('c.phone', { pattern: '\\d{10}', inputmode: 'numeric', maxlength: 10 })),
        field('Email', required('c.email', { type: 'email' })),
        field('Address', required('c.address', { minlength: 3 })),
        field('Address line 2', input('c.address_2')),
        field('PIN code', custPin),
        field('City', city),
        field('State', state),
      ),
    ),
    h(
      'fieldset',
      {},
      h('legend', {}, 'Items'),
      h('div', { class: 'form-grid' }, field('HSN code (all items)', required('hsn_code', { minlength: 2, maxlength: 10, placeholder: '5007' }))),
      items,
      h('div', { class: 'actions' }, button('Add item', { icon: 'plus', variant: 'ghost', small: true, onClick: () => addItem() })),
    ),
    h(
      'fieldset',
      {},
      h('legend', {}, 'Package & charges'),
      h(
        'div',
        { class: 'form-grid' },
        field('Weight (kg)', num('weight', { min: 0.01, value: 0.5 })),
        field('Length (cm)', num('length', { min: 1, value: 30 })),
        field('Breadth (cm)', num('breadth', { min: 1, value: 25 })),
        field('Height (cm)', num('height', { min: 1, value: 5 })),
        field('Shipping charges (₹)', num('shipping_charges', { value: 0 })),
        field('Discount (₹)', num('discount', { value: 0 })),
      ),
    ),
    h('div', { class: 'actions form-actions' }, h('span', { class: 'muted' }, 'Items total: ', total), sampleButton, checkButton),
  );

  // ---------- Couriers + booking (popup) ----------
  type Order = Omit<BookShipmentRequest, 'provider' | 'courier_id'>;

  const readOrder = (): Order => {
    const v = formValues(form);
    return {
      order_number: v.order_number,
      pickup: { postcode: v.pickup_postcode, shiprocket_location: v.shiprocket_location || undefined, ithink_warehouse_id: v.ithink_warehouse_id ? Number(v.ithink_warehouse_id) : undefined },
      customer: {
        name: v['c.name'], phone: v['c.phone'], email: v['c.email'], address: v['c.address'], address_2: v['c.address_2'] || undefined,
        city: v['c.city'], state: v['c.state'], pincode: v['c.pincode'],
      },
      items: readItems(items).map((i) => ({ name: i.name, sku: i.sku, quantity: i.units, price: i.selling_price, hsn_code: v.hsn_code })),
      payment: v.payment as BookShipmentRequest['payment'],
      weight: Number(v.weight), length: Number(v.length), breadth: Number(v.breadth), height: Number(v.height),
      shipping_charges: Number(v.shipping_charges) || 0,
      discount: Number(v.discount) || 0,
      reseller_name: v.reseller_name || undefined,
    };
  };

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const order = readOrder();
    openModal(`Choose a courier · ${order.order_number}`, (close) => renderCourierChoice(order, close, () => {
      close();
      resetForNextOrder();
    }));
  });

  const resetForNextOrder = () => {
    (form.elements.namedItem('order_number') as HTMLInputElement).value = '';
    (form.elements.namedItem('order_number') as HTMLInputElement).focus();
  };

  sampleButton.addEventListener('click', () => {
    for (const [name, value] of Object.entries({ ...SAMPLE, order_number: `SCZ-TEST-${Date.now()}` })) {
      const control = form.elements.namedItem(name) as HTMLInputElement | HTMLSelectElement | null;
      if (control) control.value = value;
    }
    items.replaceChildren();
    SAMPLE_ITEMS.forEach(addItem);
    recalc();
  });

  return page('Ship an order', card('Order', form));
}

// What a provider status means for the merchant.
function partnerIssue(p: ProviderResult): string | null {
  if (p.status === 'ok') return null;
  if (p.status === 'timeout') return `${partner(p.provider)} did not answer in time, so its couriers are missing. Check again to retry.`;
  return `${partner(p.provider)} could not give rates: ${p.message ?? 'unknown error'}.`;
}

/** Popup body: asks both partners, lists couriers, books the chosen one and shows the result. */
function renderCourierChoice(order: Omit<BookShipmentRequest, 'provider' | 'courier_id'>, close: () => void, onNext: () => void): HTMLElement {
  const body = resultArea();
  const itemsTotal = order.items.reduce((sum, i) => sum + i.quantity * i.price, 0);
  const summary = h(
    'p',
    { class: 'muted' },
    `${order.pickup.postcode} → ${order.customer.pincode} · ${order.weight} kg · ${order.length}×${order.breadth}×${order.height} cm · ${order.payment === 'cod' ? 'Cash on Delivery' : 'Prepaid'} · ${rupees(itemsTotal)}`,
  );

  // A partner can only book from a pickup it knows.
  const bookable = (q: Quote) => (q.provider === 'shiprocket' ? !!order.pickup.shiprocket_location : q.provider === 'ithink' ? !!order.pickup.ithink_warehouse_id : true);

  const showSuccess = (r: BookShipmentResult, q: Quote) =>
    body.show(
      h('div', { class: 'alert alert-success alert-block' }, h('strong', {}, `Booked with ${partner(r.provider)}`), h('p', {}, `AWB ${r.awb} · ${r.courier_name ?? q.courier_name}`)),
      keyValues([
        ['Order number', r.order_number],
        ['AWB', h('strong', {}, dash(r.awb))],
        ['Courier', dash(r.courier_name ?? q.courier_name)],
        ['Charge', rupees(q.rate)],
        [`${partner(r.provider)} order`, dash(r.provider_order_id)],
        ['Pickup scheduled', dash(r.pickup_scheduled_date)],
      ]),
      h(
        'div',
        { class: 'actions form-actions' },
        r.tracking_url ? h('a', { class: 'btn btn-secondary', href: r.tracking_url, target: '_blank', rel: 'noopener' }, 'Track shipment') : null,
        button('Close', { variant: 'secondary', onClick: close }),
        button('Ship another order', { icon: 'plus', onClick: onNext }),
      ),
    );

  const showQuotes = (data: QuoteResponse) => {
    const issues = data.providers.map(partnerIssue).filter((x): x is string => !!x);
    const issueBox = issues.length ? h('div', { class: 'alert alert-warning alert-block' }, h('strong', {}, 'Some partners are missing'), ...issues.map((i) => h('p', {}, i))) : null;

    if (!data.serviceable) {
      body.show(
        summary,
        h(
          'div',
          { class: 'alert alert-warning alert-block' },
          h('strong', {}, 'No courier delivers to this PIN code'),
          h('p', {}, `None of the partners can deliver ${data.pickup_postcode} → ${data.delivery_postcode}${order.payment === 'cod' ? ' with Cash on Delivery' : ''}.`),
          h('p', { class: 'alert-hint' }, order.payment === 'cod' ? 'Try Prepaid, or check the customer PIN code.' : 'Check the customer PIN code.'),
        ),
        issueBox,
        h('div', { class: 'actions form-actions' }, button('Edit order', { icon: 'pencil', variant: 'secondary', onClick: close })),
      );
      return;
    }

    let chosen: Quote | null = null;
    const result = resultArea();
    const selection = h('span', { class: 'muted' }, 'Pick a courier');
    const bookButton = button('Book courier', { icon: 'truck', disabled: true });
    const pick = (q: Quote) => {
      // The choice is kept when switching between the Cheapest / Fastest tabs.
      const radio = h('input', { type: 'radio', name: 'courier', 'aria-label': `Choose ${q.courier_name}`, disabled: !bookable(q), checked: !!chosen && same(chosen, q) });
      radio.addEventListener('change', () => {
        chosen = q;
        selection.replaceChildren('Selected: ', h('strong', {}, `${partner(q.provider)} · ${q.courier_name} · ${rupees(q.rate)}`));
        bookButton.disabled = false;
        result.show(null);
      });
      return radio;
    };
    const tags = (q: Quote) =>
      h(
        'span',
        { class: 'tags' },
        same(data.cheapest, q) ? badge('Cheapest', 'ok') : null,
        same(data.fastest, q) ? badge('Fastest') : null,
        bookable(q) ? null : badge(q.provider === 'ithink' ? 'Pick an iThink warehouse' : 'Pick a Shiprocket pickup', 'off'),
      );

    bookButton.addEventListener('click', async () => {
      const q = chosen;
      if (!q) return;
      if (!await ask(`Book ${q.courier_name} with ${partner(q.provider)} for ${rupees(q.rate)}?\n${partner(q.provider)} charges this to its wallet.`)) return;
      void withBusy(bookButton, async () => {
        try {
          const r = await bookShipment({ ...order, provider: q.provider, courier_id: q.courier_id });
          if (r.booked) {
            showSuccess(r, q);
            return;
          }
          result.show(h('div', { class: 'alert alert-warning alert-block' }, h('strong', {}, 'Order created, but no courier was booked'), h('p', {}, r.message),
            h('p', { class: 'alert-hint' }, 'Pick another courier, or book it later from the partner panel.')));
        } catch (error) {
          result.show(errorBox(error, `Could not book with ${partner(q.provider)}`));
        }
      });
    });

    // Two orders of the same couriers: cheapest first (as returned) or fastest first (days, then price).
    const byPrice = data.quotes;
    const bySpeed = [...data.quotes].sort(
      (a, b) => (a.estimated_delivery_days ?? Infinity) - (b.estimated_delivery_days ?? Infinity) || (a.rate ?? Infinity) - (b.rate ?? Infinity),
    );
    const courierTable = (rows: Quote[]) =>
      table<Quote>(
        [
          { label: '', value: pick },
          { label: 'Partner', value: (q) => badge(partner(q.provider)) },
          { label: 'Courier', value: (q) => h('div', {}, h('strong', {}, q.courier_name), tags(q)) },
          { label: 'Total', value: (q) => h('strong', {}, rupees(q.rate)), align: 'right' },
          { label: 'COD fee', value: (q) => rupees(q.cod_charges), align: 'right' },
          { label: 'Delivery', value: (q) => `${dash(q.estimated_delivery_days)} day(s)${q.etd ? ` · ${q.etd}` : ''}` },
          { label: 'Mode', value: (q) => dash(q.mode) },
        ],
        rows,
      );
    const list = h('div', {});
    const sortTabs = [
      { label: `Cheapest first${data.cheapest ? ` · ${rupees(data.cheapest.rate)}` : ''}`, rows: byPrice },
      { label: `Fastest first${data.fastest ? ` · ${dash(data.fastest.estimated_delivery_days)} day(s)` : ''}`, rows: bySpeed },
    ].map((t) => {
      const tab = h('button', { type: 'button', class: 'tab-link', role: 'tab' }, t.label);
      tab.addEventListener('click', () => showTab(t.rows, tab));
      return tab;
    });
    const showTab = (rows: Quote[], active: HTMLButtonElement) => {
      sortTabs.forEach((b) => b.setAttribute('aria-selected', String(b === active)));
      list.replaceChildren(courierTable(rows));
    };
    showTab(byPrice, sortTabs[0]);

    body.show(
      summary,
      issueBox,
      h('div', { class: 'tabs-block' }, h('div', { class: 'tab-list', role: 'tablist', 'aria-label': 'Sort couriers' }, ...sortTabs), list),
      result.el,
      h('div', { class: 'actions form-actions sticky-actions' }, selection, button('Edit order', { variant: 'secondary', onClick: close }), bookButton),
    );
  };

  const load = async () => {
    body.show(summary, h('p', { class: 'empty' }, 'Asking Shiprocket and iThink…'));
    try {
      showQuotes(
        await getQuotes({
          pickup_postcode: order.pickup.postcode,
          delivery_postcode: order.customer.pincode,
          weight: String(order.weight),
          cod: order.payment === 'cod',
          declared_value: String(Math.max(itemsTotal, 1)),
          length: String(order.length),
          breadth: String(order.breadth),
          height: String(order.height),
        }),
      );
    } catch (error) {
      body.show(summary, errorBox(error, 'Could not check couriers'),
        h('div', { class: 'actions form-actions' }, button('Edit order', { variant: 'secondary', onClick: close }), button('Try again', { icon: 'refresh', onClick: () => void load() })));
    }
  };
  void load();
  return body.el;
}
