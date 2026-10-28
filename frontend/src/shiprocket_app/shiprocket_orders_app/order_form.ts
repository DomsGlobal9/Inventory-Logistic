import { h, formValues } from '../../core/dom';
import { alertBox, field, resultArea, withBusy } from '../../core/components';
import { getPincodeDetails } from '../../pincode_app/api';
import type { PickupLocation } from '../shiprocket_pickup_app/types';
import { createOrder, updateOrder } from './api';
import type { CustomerAddress, OrderItem, OrderRequest, PaymentMethod } from './types';

type Attrs = Record<string, string | number | boolean>;
const input = (name: string, attrs: Attrs = {}) => h('input', { name, ...attrs });
const required = (name: string, attrs: Attrs = {}) => input(name, { required: true, ...attrs });
const rupees = (value: number) => `₹${value.toFixed(2)}`;

export function pickupSelect(name: string, pickups: PickupLocation[]): HTMLSelectElement {
  return h(
    'select',
    { name, required: true },
    ...pickups.map((p) => h('option', { value: p.pickup_location ?? '' }, `${p.pickup_location} · ${p.city ?? ''} ${p.pin_code ?? ''}`)),
  );
}

// Customer address block; the PIN code fills city and state from our pincode API.
export function addressFields(prefix: string, emailRequired: boolean): HTMLElement {
  const pincode = required(`${prefix}.pincode`, { pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, placeholder: '560038' });
  const city = required(`${prefix}.city`, { maxlength: 30 });
  const state = required(`${prefix}.state`);
  pincode.addEventListener('change', async () => {
    if (!/^\d{6}$/.test(pincode.value)) return;
    try {
      const details = await getPincodeDetails(pincode.value, 'internal');
      if (!city.value) city.value = (details.district ?? '').slice(0, 30);
      if (!state.value) state.value = details.state ?? '';
    } catch {
      // Unknown PIN: the user types city and state manually.
    }
  });

  return h(
    'div',
    { class: 'form-grid' },
    field('First name', required(`${prefix}.first_name`)),
    field('Last name', input(`${prefix}.last_name`)),
    field('Phone', required(`${prefix}.phone`, { pattern: '\\d{10}', inputmode: 'numeric', maxlength: 10 })),
    field('Email', input(`${prefix}.email`, { type: 'email', required: emailRequired })),
    field('Address', required(`${prefix}.address`, { minlength: 3, placeholder: 'Flat / house, street' })),
    field('Address line 2', input(`${prefix}.address_2`)),
    field('PIN code', pincode, 'Fills city and state'),
    field('City', city),
    field('State', state),
    field('Country', required(`${prefix}.country`, { value: 'India' })),
  );
}

export function readAddress(values: Record<string, string>, prefix: string): CustomerAddress {
  const get = (key: string) => values[`${prefix}.${key}`] || undefined;
  return {
    first_name: get('first_name') ?? '',
    last_name: get('last_name'),
    address: get('address') ?? '',
    address_2: get('address_2'),
    city: get('city') ?? '',
    state: get('state') ?? '',
    country: get('country') ?? 'India',
    pincode: get('pincode') ?? '',
    email: get('email'),
    phone: get('phone') ?? '',
  };
}

function itemRow(onChange: () => void): HTMLElement {
  const cell = (key: string, attrs: Attrs) => h('input', { 'data-item': key, required: true, ...attrs });
  const remove = h('button', { type: 'button', class: 'btn btn-ghost', 'aria-label': 'Remove item' }, '✕');
  const row = h(
    'div',
    { class: 'item-row' },
    field('Product', cell('name', { placeholder: 'Silk Saree - Maroon' })),
    field('SKU (optional)', cell('sku', { required: false, maxlength: 50, placeholder: 'Auto from name' })),
    field('Units', cell('units', { type: 'number', min: 1, step: 1, value: 1 })),
    field('Price / unit (₹)', cell('selling_price', { type: 'number', min: 0, step: '0.01' })),
    remove,
  );
  remove.addEventListener('click', () => {
    row.remove();
    onChange();
  });
  return row;
}

function readItems(container: HTMLElement): OrderItem[] {
  return [...container.querySelectorAll<HTMLElement>('.item-row')].map((row) => {
    const value = (key: string) => row.querySelector<HTMLInputElement>(`[data-item="${key}"]`)!.value.trim();
    return { name: value('name'), sku: value('sku') || undefined, units: Number(value('units')), selling_price: Number(value('selling_price')) };
  });
}

// One form for both actions: "Create order" (POST) and "Update order" (PUT, matched by order number).
export function renderOrderForm(pickups: PickupLocation[], onSaved: (orderId: number | null) => void): HTMLElement {
  const result = resultArea();
  const items = h('div', { class: 'stack' });
  const subTotal = h('strong', {}, rupees(0));
  const discount = input('total_discount', { type: 'number', min: 0, step: '0.01', value: 0 });

  const recalc = () => {
    const total = readItems(items).reduce((sum, i) => sum + (i.units || 0) * (i.selling_price || 0), 0);
    subTotal.textContent = rupees(Math.max(total - (Number(discount.value) || 0), 0));
  };
  const addItem = () => items.append(itemRow(recalc));
  addItem();

  const shippingToggle = h('input', { type: 'checkbox' });
  const shippingBlock = h('div', { class: 'subsection', hidden: true }, addressFields('shipping', false));
  shippingToggle.addEventListener('change', () => {
    shippingBlock.hidden = !shippingToggle.checked;
    shippingBlock.querySelectorAll('input').forEach((el) => (el.disabled = !shippingToggle.checked));
  });
  shippingBlock.querySelectorAll('input').forEach((el) => (el.disabled = true));

  const createButton = h('button', { type: 'submit', class: 'btn', value: 'create' }, 'Create order');
  const updateButton = h('button', { type: 'submit', class: 'btn btn-secondary', value: 'update' }, 'Update existing order');
  const addItemButton = h('button', { type: 'button', class: 'btn btn-ghost' }, '+ Add item');
  addItemButton.addEventListener('click', addItem);

  const form = h(
    'form',
    { class: 'stack' },
    h(
      'fieldset',
      {},
      h('legend', {}, 'Order'),
      h(
        'div',
        { class: 'form-grid' },
        field('Order number', required('channel_order_id', { maxlength: 50, placeholder: 'SCZ-1001' }), 'Your own unique number'),
        field('Pickup location', pickupSelect('pickup_location', pickups)),
        field('Payment', h('select', { name: 'payment_method' }, h('option', { value: 'Prepaid' }, 'Prepaid'), h('option', { value: 'COD' }, 'Cash on Delivery'))),
        field('Sender name on label', input('reseller_name', { placeholder: 'Boutique name (optional)' })),
      ),
    ),
    h('fieldset', {}, h('legend', {}, 'Customer'), addressFields('billing', true),
      h('label', { class: 'checks' }, shippingToggle, ' Ship to a different address'), shippingBlock),
    h('fieldset', {}, h('legend', {}, 'Items'), items, h('div', { class: 'actions' }, addItemButton)),
    h(
      'fieldset',
      {},
      h('legend', {}, 'Package & charges'),
      h(
        'div',
        { class: 'form-grid' },
        field('Weight (kg)', required('weight', { type: 'number', min: 0.01, step: '0.01', value: 0.5 })),
        field('Length (cm)', required('length', { type: 'number', min: 0.6, step: '0.1', value: 30 })),
        field('Breadth (cm)', required('breadth', { type: 'number', min: 0.6, step: '0.1', value: 25 })),
        field('Height (cm)', required('height', { type: 'number', min: 0.6, step: '0.1', value: 5 })),
        field('Shipping charges (₹)', input('shipping_charges', { type: 'number', min: 0, step: '0.01', value: 0 })),
        field('Total discount (₹)', discount),
      ),
    ),
    h('div', { class: 'actions' }, h('span', { class: 'muted' }, 'Sub total: ', subTotal), createButton, updateButton),
    result.el,
  );
  form.addEventListener('input', recalc);

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const submitter = (event as SubmitEvent).submitter as HTMLButtonElement;
    const values = formValues(form);
    const body: OrderRequest = {
      channel_order_id: values.channel_order_id,
      pickup_location: values.pickup_location,
      payment_method: values.payment_method as PaymentMethod,
      reseller_name: values.reseller_name || undefined,
      billing: readAddress(values, 'billing'),
      shipping: shippingToggle.checked ? readAddress(values, 'shipping') : undefined,
      items: readItems(items),
      weight: Number(values.weight),
      length: Number(values.length),
      breadth: Number(values.breadth),
      height: Number(values.height),
      shipping_charges: Number(values.shipping_charges) || 0,
      total_discount: Number(values.total_discount) || 0,
    };

    void withBusy(submitter, async () => {
      try {
        if (submitter.value === 'update') {
          const updated = await updateOrder(body);
          const skipped = updated.not_updated_fields.length ? ` Not changed by Shiprocket: ${updated.not_updated_fields.join(', ')}.` : '';
          result.show(alertBox('success', `${updated.message}.${skipped}`));
          onSaved(null);
        } else {
          const created = await createOrder(body);
          result.show(alertBox('success', `${created.message} · Shiprocket order #${created.order_id} · sub total ${rupees(created.sub_total)}`));
          onSaved(created.order_id);
        }
      } catch (error) {
        result.error(error);
      }
    });
  });

  return form;
}
