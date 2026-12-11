import { ask } from '../../core/ui';
import { h, formValues } from '../../core/dom';
import { alertBox, button, field, resultArea, rupees, withBusy } from '../../core/components';
import { getPincodeDetails } from '../../pincode_app/api';
import { itemRow, readItems } from '../../shiprocket_app/shiprocket_orders_app/order_form';
import { isoDate } from '../ithink_types';
import { createOrder, syncOrder } from './api';
import type { CreateOrderRequest, SyncOrderRequest } from './types';

export type OrderFormMode = 'sync' | 'create';

type Attrs = Record<string, string | number | boolean>;
const input = (name: string, attrs: Attrs = {}) => h('input', { name, ...attrs });
const required = (name: string, attrs: Attrs = {}) => input(name, { required: true, ...attrs });
const num = (name: string, attrs: Attrs = {}) => required(name, { type: 'number', min: 0, step: '0.01', ...attrs });

const COURIERS = ['', 'delhivery', 'bluedart', 'xpressbees', 'ecom', 'ekart'];

const SAMPLE: Record<string, string> = {
  payment_mode: 'prepaid', reseller_name: 'Scaleezy Boutique',
  'c.name': 'Ananya Rao', 'c.phone': '9876543210', 'c.email': 'ananya@example.com',
  'c.address': 'Flat 402, Lake View Apartments', 'c.address_2': 'Near Indiranagar Metro',
  'c.pincode': '560038', 'c.city': 'Bengaluru', 'c.state': 'Karnataka',
  weight: '0.8', length: '30', width: '25', height: '5', hsn_code: '5007',
};
const SAMPLE_ITEMS = [
  { name: 'Silk Saree - Maroon', units: 1, selling_price: 1 },
  { name: 'Cotton Kurti - Indigo', units: 2, selling_price: 1 },
];

function customerFields(): HTMLElement {
  const pincode = required('c.pincode', { pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, placeholder: '560038' });
  const city = input('c.city');
  const state = input('c.state');
  pincode.addEventListener('change', async () => {
    if (!/^\d{6}$/.test(pincode.value)) return;
    try {
      const details = await getPincodeDetails(pincode.value, 'internal');
      if (!city.value) city.value = details.district ?? '';
      if (!state.value) state.value = details.state ?? '';
    } catch {
      // Unknown PIN: typed manually.
    }
  });
  return h(
    'div',
    { class: 'form-grid' },
    field('Name', required('c.name')),
    field('Phone', required('c.phone', { pattern: '\\d{10}', inputmode: 'numeric', maxlength: 10 })),
    field('Email', input('c.email', { type: 'email' })),
    field('Address', required('c.address', { minlength: 3 })),
    field('Address line 2', input('c.address_2')),
    field('PIN code', pincode),
    field('City', city),
    field('State', state),
  );
}

/** Sync (push to the iThink panel, free) or create (book a courier + AWB, charged). */
export function renderIThinkOrderForm(mode: OrderFormMode, onSaved: (message: string) => void): HTMLElement {
  const booking = mode === 'create';
  const result = resultArea();
  const items = h('div', { class: 'stack' });
  const total = h('strong', {}, rupees(0));
  const recalc = () => (total.textContent = rupees(readItems(items).reduce((sum, i) => sum + (i.units || 0) * (i.selling_price || 0), 0)));
  const addItem = (item?: Parameters<typeof itemRow>[1]) => items.append(itemRow(recalc, item));
  addItem();

  const submit = button(booking ? 'Book courier' : 'Sync order', { icon: booking ? 'truck' : 'plus', type: 'submit' });
  const sampleButton = button('Fill sample', { icon: 'zap', variant: 'secondary' });

  const form = h(
    'form',
    { class: 'stack' },
    booking ? alertBox('warning', 'Booking assigns a courier and AWB immediately and charges the iThink wallet.') : null,
    h(
      'fieldset',
      {},
      h('legend', {}, 'Order'),
      h(
        'div',
        { class: 'form-grid' },
        field('Order number', required('order_number', { maxlength: 50, placeholder: 'SCZ-1001' })),
        field('Order date', required('order_date', { type: 'date', value: isoDate(new Date()) })),
        field('Payment', h('select', { name: 'payment_mode' }, h('option', { value: 'prepaid' }, 'Prepaid'), h('option', { value: 'cod' }, 'Cash on Delivery'))),
        field('Sender name on label', input('reseller_name', { placeholder: 'Optional' })),
        booking ? field('Pickup warehouse ID', required('pickup_address_id', { type: 'number', min: 1 })) : null,
        booking ? field('Return warehouse ID', input('return_address_id', { type: 'number', min: 1, placeholder: 'Same as pickup' })) : null,
        booking ? field('Courier', h('select', { name: 'courier' }, ...COURIERS.map((c) => h('option', { value: c }, c ? c[0].toUpperCase() + c.slice(1) : 'iThink chooses')))) : null,
        booking ? field('Service', h('select', { name: 'service_type' }, h('option', { value: '' }, 'Default'), h('option', { value: 'surface' }, 'Surface'), h('option', { value: 'air' }, 'Air'))) : null,
      ),
    ),
    h('fieldset', {}, h('legend', {}, 'Customer'), customerFields()),
    h('fieldset', {}, h('legend', {}, 'Items'), h('div', { class: 'form-grid' }, field('HSN code (all items)', required('hsn_code', { minlength: 2, maxlength: 10, placeholder: '5007' }))), items, h('div', { class: 'actions' }, button('Add item', { icon: 'plus', variant: 'ghost', small: true, onClick: () => addItem() }))),
    h(
      'fieldset',
      {},
      h('legend', {}, 'Package & charges'),
      h(
        'div',
        { class: 'form-grid' },
        field('Weight (kg)', num('weight', { min: 0.01, value: 0.5 })),
        field('Length (cm)', num('length', { min: 1, value: 30 })),
        field('Width (cm)', num('width', { min: 1, value: 25 })),
        field('Height (cm)', num('height', { min: 1, value: 5 })),
        field('Shipping charges (₹)', num('shipping_charges', { value: 0 })),
        field('Discount (₹)', num('total_discount', { value: 0 })),
      ),
    ),
    h('div', { class: 'actions form-actions' }, h('span', { class: 'muted' }, 'Items total: ', total), sampleButton, submit),
    result.el,
  );

  sampleButton.addEventListener('click', () => {
    for (const [name, value] of Object.entries({ ...SAMPLE, order_number: `SCZ-TEST-${Date.now()}` })) {
      const control = form.elements.namedItem(name) as HTMLInputElement | HTMLSelectElement | null;
      if (control) control.value = value;
    }
    items.replaceChildren();
    SAMPLE_ITEMS.forEach(addItem);
    recalc();
  });

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const v = formValues(form);
    const products = readItems(items).map((i) => ({ name: i.name, sku: i.sku, quantity: i.units, price: i.selling_price, hsn_code: v.hsn_code }));
    const itemsTotal = products.reduce((sum, p) => sum + p.quantity * p.price, 0);
    const discount = Number(v.total_discount) || 0;
    const shipping = Number(v.shipping_charges) || 0;
    const body: SyncOrderRequest = {
      order_number: v.order_number,
      order_date: v.order_date,
      total_amount: Math.max(itemsTotal + shipping - discount, 1),
      customer: {
        name: v['c.name'], phone: v['c.phone'], email: v['c.email'] || undefined, address: v['c.address'],
        address_2: v['c.address_2'] || undefined, pincode: v['c.pincode'], city: v['c.city'] || undefined, state: v['c.state'] || undefined,
      },
      products,
      weight: Number(v.weight), length: Number(v.length), width: Number(v.width), height: Number(v.height),
      payment_mode: v.payment_mode as SyncOrderRequest['payment_mode'],
      shipping_charges: shipping,
      total_discount: discount,
      reseller_name: v.reseller_name || undefined,
    };
    if (booking && !await ask(`Book a courier for ${body.order_number}? The freight is charged to the iThink wallet.`)) return;

    void withBusy(submit, async () => {
      try {
        if (booking) {
          const created = await createOrder({
            ...body,
            pickup_address_id: Number(v.pickup_address_id),
            return_address_id: v.return_address_id ? Number(v.return_address_id) : undefined,
            courier: v.courier || undefined,
            service_type: (v.service_type || undefined) as CreateOrderRequest['service_type'],
          });
          onSaved(`${created.message}${created.courier ? ` · ${created.courier}` : ''}`);
        } else {
          onSaved((await syncOrder(body)).message);
        }
      } catch (error) {
        result.error(error);
      }
    });
  });
  return form;
}
