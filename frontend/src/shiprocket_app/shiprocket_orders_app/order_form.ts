import { h, formValues } from '../../core/dom';
import { alertBox, field, resultArea, withBusy } from '../../core/components';
import { getPincodeDetails } from '../../pincode_app/api';
import type { PickupLocation } from '../shiprocket_pickup_app/types';
import { createOrder, updateOrder } from './api';
import type { CustomerAddress, OrderDetail, OrderItem, OrderRequest, PaymentMethod } from './types';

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

export function itemRow(onChange: () => void, item?: Partial<OrderItem>): HTMLElement {
  const cell = (key: keyof OrderItem, attrs: Attrs) =>
    h('input', { 'data-item': key, required: true, ...attrs, ...(item?.[key] !== undefined ? { value: String(item[key]) } : {}) });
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

export function readItems(container: HTMLElement): OrderItem[] {
  return [...container.querySelectorAll<HTMLElement>('.item-row')].map((row) => {
    const value = (key: string) => row.querySelector<HTMLInputElement>(`[data-item="${key}"]`)!.value.trim();
    return { name: value('name'), sku: value('sku') || undefined, units: Number(value('units')), selling_price: Number(value('selling_price')) };
  });
}

// Shiprocket order details -> form values, used to pre-fill the edit form.
function valuesFromOrder(order: OrderDetail): Record<string, string> {
  const [firstName, ...rest] = (order.customer_name ?? '').trim().split(/\s+/);
  const [length, breadth, height] = (order.shipments[0]?.dimensions ?? '').split('x').map(Number);
  const values: Record<string, string | number | null | undefined> = {
    channel_order_id: order.channel_order_id,
    pickup_location: order.pickup_location,
    payment_method: (order.payment_method ?? '').toLowerCase() === 'cod' ? 'COD' : 'Prepaid',
    'billing.first_name': firstName,
    'billing.last_name': rest.join(' '),
    'billing.phone': /^\d{10}$/.test(order.customer_phone ?? '') ? order.customer_phone : undefined, // Shiprocket may mask it as xxxxxxxxxx
    'billing.email': order.customer_email,
    'billing.address': order.customer_address,
    'billing.address_2': order.customer_address_2,
    'billing.city': order.customer_city,
    'billing.state': order.customer_state,
    'billing.pincode': order.customer_pincode,
    'billing.country': order.customer_country,
    weight: order.shipments[0]?.weight || undefined,
    length: length || undefined,
    breadth: breadth || undefined,
    height: height || undefined,
    total_discount: order.discount ?? undefined,
  };
  return Object.fromEntries(Object.entries(values).filter(([, v]) => v !== null && v !== undefined && v !== '').map(([k, v]) => [k, String(v)]));
}

// "Fill sample data" in the create form: a complete test order with 3 items and a fresh order number.
const SAMPLE_ITEMS: Partial<OrderItem>[] = [
  { name: 'Silk Saree - Maroon', units: 1, selling_price: 2499 },
  { name: 'Cotton Kurti - Indigo', units: 2, selling_price: 899 },
  { name: 'Embroidered Dupatta', units: 1, selling_price: 649 },
];

const sampleValues = (): Record<string, string> => ({
  channel_order_id: `SCZ-TEST-${Date.now()}`,
  payment_method: 'Prepaid',
  reseller_name: 'Scaleezy Boutique',
  'billing.first_name': 'Ananya',
  'billing.last_name': 'Rao',
  'billing.phone': '9876543210',
  'billing.email': 'ananya@example.com',
  'billing.address': 'Flat 402, Lake View Apartments',
  'billing.address_2': 'Near Indiranagar Metro',
  'billing.pincode': '560038',
  'billing.city': 'Bengaluru',
  'billing.state': 'Karnataka',
  'billing.country': 'India',
  weight: '1.2',
  length: '35',
  breadth: '30',
  height: '8',
  shipping_charges: '0',
  total_discount: '100',
});

function setFormValues(form: HTMLFormElement, values: Record<string, string>): void {
  for (const [name, value] of Object.entries(values)) {
    const control = form.elements.namedItem(name) as HTMLInputElement | HTMLSelectElement | null;
    // A <select> only takes values it has an option for; otherwise keep its default.
    if (control && !(control instanceof HTMLSelectElement && ![...control.options].some((o) => o.value === value))) {
      control.value = value;
    }
  }
}

/**
 * Create form, or edit form when `existing` is given (pre-filled, order number locked, saved with PUT).
 * `onSaved` receives the Shiprocket order ID and a message to show.
 */
export function renderOrderForm(
  pickups: PickupLocation[],
  onSaved: (orderId: number | null, message: string) => void,
  existing?: OrderDetail,
): HTMLElement {
  const editing = existing !== undefined;
  const phoneHidden = editing && !/^\d{10}$/.test(existing.customer_phone ?? '');
  const result = resultArea();
  const items = h('div', { class: 'stack' });
  const subTotal = h('strong', {}, rupees(0));
  const discount = input('total_discount', { type: 'number', min: 0, step: '0.01', value: 0 });

  const recalc = () => {
    const total = readItems(items).reduce((sum, i) => sum + (i.units || 0) * (i.selling_price || 0), 0);
    subTotal.textContent = rupees(Math.max(total - (Number(discount.value) || 0), 0));
  };
  const addItem = (item?: Partial<OrderItem>) => items.append(itemRow(recalc, item));
  const existingItems = (existing?.products ?? []).map((p) => ({
    name: p.name ?? '', sku: p.sku ?? undefined, units: p.quantity ?? 1, selling_price: p.selling_price ?? undefined,
  }));
  (existingItems.length ? existingItems : [undefined]).forEach(addItem);

  const shippingToggle = h('input', { type: 'checkbox' });
  const shippingBlock = h('div', { class: 'subsection', hidden: true }, addressFields('shipping', false));
  shippingToggle.addEventListener('change', () => {
    shippingBlock.hidden = !shippingToggle.checked;
    shippingBlock.querySelectorAll('input').forEach((el) => (el.disabled = !shippingToggle.checked));
  });
  shippingBlock.querySelectorAll('input').forEach((el) => (el.disabled = true));

  const submit = h('button', { type: 'submit', class: 'btn' }, editing ? 'Save changes' : 'Create order');
  const addItemButton = h('button', { type: 'button', class: 'btn btn-ghost' }, '+ Add item');
  addItemButton.addEventListener('click', () => addItem());
  const sampleButton = editing ? null : h('button', { type: 'button', class: 'btn btn-secondary' }, 'Fill sample data');

  const form = h(
    'form',
    { class: 'stack' },
    editing
      ? alertBox('info', 'Shiprocket only applies changes to items, payment and package before a courier is assigned. Use the order details to change the delivery address or pickup location.')
      : null,
    phoneHidden
      ? alertBox('warning', "Shiprocket hides the customer's phone from this API user, so please enter it again. To stop this, allow Buyer's Details Access for the API user in Shiprocket (Settings → API).")
      : null,
    sampleButton
      ? h('div', { class: 'actions sample-bar' }, h('span', { class: 'muted' }, 'Testing? Fill the whole form with a sample order (3 items).'), sampleButton)
      : null,
    h(
      'fieldset',
      {},
      h('legend', {}, 'Order'),
      h(
        'div',
        { class: 'form-grid' },
        field('Order number', required('channel_order_id', { maxlength: 50, placeholder: 'SCZ-1001', readonly: editing }), editing ? 'Cannot be changed' : 'Your own unique number'),
        field('Pickup location', pickupSelect('pickup_location', pickups)),
        field('Payment', h('select', { name: 'payment_method' }, h('option', { value: 'Prepaid' }, 'Prepaid'), h('option', { value: 'COD' }, 'Cash on Delivery'))),
        field('Sender name on label', input('reseller_name', { placeholder: 'Boutique name (optional)' })),
      ),
    ),
    h('fieldset', {}, h('legend', {}, 'Customer'), addressFields('billing', true),
      editing ? null : h('label', { class: 'checks' }, shippingToggle, ' Ship to a different address'), shippingBlock),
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
        field('Shipping charges (₹)', input('shipping_charges', { type: 'number', min: 0, step: '0.01', value: 0 }), 'What the customer pays for delivery'),
        field('Total discount (₹)', discount),
      ),
    ),
    h('div', { class: 'actions form-actions' }, h('span', { class: 'muted' }, 'Sub total: ', subTotal), submit),
    result.el,
  );

  if (existing) setFormValues(form, valuesFromOrder(existing));
  sampleButton?.addEventListener('click', () => {
    setFormValues(form, sampleValues());
    items.replaceChildren();
    SAMPLE_ITEMS.forEach(addItem);
    result.show(null);
    recalc();
  });
  form.addEventListener('input', recalc);
  recalc();

  form.addEventListener('submit', (event) => {
    event.preventDefault();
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

    void withBusy(submit, async () => {
      try {
        if (existing) {
          const updated = await updateOrder(body);
          const skipped = updated.not_updated_fields.length ? ` Not changed by Shiprocket: ${updated.not_updated_fields.join(', ')}.` : '';
          onSaved(existing.id, `${updated.message}.${skipped}`);
        } else {
          const created = await createOrder(body);
          onSaved(created.order_id, `${created.message} · Shiprocket order #${created.order_id} · sub total ${rupees(created.sub_total)}`);
        }
      } catch (error) {
        result.error(error);
      }
    });
  });

  return form;
}
