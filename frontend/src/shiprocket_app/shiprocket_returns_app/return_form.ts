import { h, formValues } from '../../core/dom';
import { field, resultArea, withBusy } from '../../core/components';
import type { PickupLocation } from '../shiprocket_pickup_app/types';
import { addressFields, itemRow, pickupSelect, readAddress, readItems } from '../shiprocket_orders_app/order_form';
import type { CustomerAddress } from '../shiprocket_orders_app/types';
import { createReturn } from './api';
import type { CreateReturnRequest } from './types';

// A subset of Shiprocket's return_reason values that fit a boutique.
const RETURN_REASONS = [
  'Size not as expected', 'Does not fit', 'Quality not as expected', 'Item is damaged', 'Received wrong item',
  'Wrong item or Wrong colour was sent', 'Not as described', 'Changed my mind', 'Other',
];

type Attrs = Record<string, string | number | boolean>;
const required = (name: string, attrs: Attrs = {}) => h('input', { name, required: true, ...attrs });

// The boutique's pickup location is where the returned parcel goes.
const addressFromPickup = (p: PickupLocation): CustomerAddress => ({
  first_name: p.name ?? p.pickup_location ?? '',
  address: p.address ?? '',
  address_2: p.address_2 ?? undefined,
  city: (p.city ?? '').slice(0, 30),
  state: p.state ?? '',
  country: p.country ?? 'India',
  pincode: p.pin_code ?? '',
  email: p.email ?? undefined,
  phone: p.phone ?? '',
});

const SAMPLE: Record<string, string> = {
  'customer.first_name': 'Ananya', 'customer.last_name': 'Rao', 'customer.phone': '9876543210', 'customer.email': 'ananya@example.com',
  'customer.address': 'Flat 402, Lake View Apartments', 'customer.address_2': 'Near Indiranagar Metro', 'customer.pincode': '560038',
  'customer.city': 'Bengaluru', 'customer.state': 'Karnataka', 'customer.country': 'India',
  return_reason: 'Size not as expected', payment_method: 'Prepaid', weight: '0.8', length: '30', breadth: '25', height: '5',
};

export function renderReturnForm(pickups: PickupLocation[], onSaved: (message: string) => void): HTMLElement {
  const result = resultArea();
  const items = h('div', { class: 'stack' });
  const addItem = (item?: Parameters<typeof itemRow>[1]) => items.append(itemRow(() => {}, item));
  addItem();

  const addItemButton = h('button', { type: 'button', class: 'btn btn-ghost' }, '+ Add item');
  addItemButton.addEventListener('click', () => addItem());
  const sampleButton = h('button', { type: 'button', class: 'btn btn-secondary' }, 'Fill sample data');
  const submit = h('button', { type: 'submit', class: 'btn' }, 'Create return');

  const form = h(
    'form',
    { class: 'stack' },
    h('div', { class: 'actions sample-bar' }, h('span', { class: 'muted' }, 'Testing? Fill the form with a sample return.'), sampleButton),
    h(
      'fieldset',
      {},
      h('legend', {}, 'Return'),
      h(
        'div',
        { class: 'form-grid' },
        field('Return number', required('channel_order_id', { maxlength: 50, placeholder: 'RET-SCZ-1001' }), 'Unique, e.g. RET- + order number'),
        field('Return to (boutique)', pickupSelect('return_to', pickups)),
        field('Reason', h('select', { name: 'return_reason' }, ...RETURN_REASONS.map((r) => h('option', { value: r }, r)))),
        field('Original payment', h('select', { name: 'payment_method' }, h('option', { value: 'Prepaid' }, 'Prepaid'), h('option', { value: 'COD' }, 'Cash on Delivery'))),
      ),
    ),
    h('fieldset', {}, h('legend', {}, 'Customer (pickup address)'), addressFields('customer', true)),
    h('fieldset', {}, h('legend', {}, 'Items being returned'), items, h('div', { class: 'actions' }, addItemButton)),
    h(
      'fieldset',
      {},
      h('legend', {}, 'Package'),
      h(
        'div',
        { class: 'form-grid' },
        field('Weight (kg)', required('weight', { type: 'number', min: 0.01, step: '0.01', value: 0.5 })),
        field('Length (cm)', required('length', { type: 'number', min: 0.6, step: '0.1', value: 30 })),
        field('Breadth (cm)', required('breadth', { type: 'number', min: 0.6, step: '0.1', value: 25 })),
        field('Height (cm)', required('height', { type: 'number', min: 0.6, step: '0.1', value: 5 })),
      ),
    ),
    h('div', { class: 'actions form-actions' }, submit),
    result.el,
  );

  sampleButton.addEventListener('click', () => {
    for (const [name, value] of Object.entries({ ...SAMPLE, channel_order_id: `RET-TEST-${Date.now()}` })) {
      const control = form.elements.namedItem(name) as HTMLInputElement | HTMLSelectElement | null;
      if (control) control.value = value;
    }
    items.replaceChildren();
    addItem({ name: 'Silk Saree - Maroon', units: 1, selling_price: 2499 });
    result.show(null);
  });

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const values = formValues(form);
    const returnTo = pickups.find((p) => p.pickup_location === values.return_to) ?? pickups[0];
    const body: CreateReturnRequest = {
      channel_order_id: values.channel_order_id,
      customer: readAddress(values, 'customer'),
      return_to: addressFromPickup(returnTo),
      items: readItems(items).map((item) => ({ ...item, return_reason: values.return_reason })),
      payment_method: values.payment_method as 'Prepaid' | 'COD',
      weight: Number(values.weight),
      length: Number(values.length),
      breadth: Number(values.breadth),
      height: Number(values.height),
    };
    void withBusy(submit, async () => {
      try {
        const created = await createReturn(body);
        onSaved(`${created.message} · Shiprocket return #${created.order_id} · status ${created.status}`);
      } catch (error) {
        result.error(error);
      }
    });
  });

  return form;
}
