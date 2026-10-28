import { h, formValues } from '../../core/dom';
import { alertBox, badge, dash, field, keyValues, resultArea, table, withBusy } from '../../core/components';
import type { PickupLocation } from '../shiprocket_pickup_app/types';
import { cancelOrders, changePickupLocation, getOrder, updateDeliveryAddress, updateDeliveryAddressBulk } from './api';
import { pickupSelect } from './order_form';
import type { DeliveryAddressRequest, OrderDetail, OrderProduct, OrderShipment } from './types';

// Called after an action: shows the message and reloads the order.
type Notify = (message: string, kind?: 'success' | 'warning') => void;

const input = (name: string, value: string | null, attrs: Record<string, string | number | boolean> = {}) =>
  h('input', { name, value: value ?? '', ...attrs });

// "16161617, 16161618" -> [16161617, 16161618], without the current order and duplicates.
const parseOrderIds = (text: string, currentId: number): number[] =>
  [...new Set(text.split(/[\s,]+/).filter(Boolean).map(Number))].filter((id) => Number.isInteger(id) && id > 0 && id !== currentId);

async function saveAddress(orderId: number, otherIds: number[], body: DeliveryAddressRequest, onDone: Notify): Promise<void> {
  if (otherIds.length === 0) {
    onDone((await updateDeliveryAddress(orderId, body)).message);
    return;
  }
  const result = await updateDeliveryAddressBulk([orderId, ...otherIds], body);
  const failures = result.failed.map((f) => `#${f.order_id} (${f.message})`).join(', ');
  onDone(failures ? `${result.message}. Not updated: ${failures}` : result.message, failures ? 'warning' : 'success');
}

function addressForm(order: OrderDetail, onDone: Notify): HTMLElement {
  const result = resultArea();
  const submit = h('button', { type: 'submit', class: 'btn' }, 'Update address');
  const form = h(
    'form',
    { class: 'form-grid' },
    field('Customer name', input('customer_name', order.customer_name, { required: true })),
    field('Phone', input('phone', order.customer_phone, { required: true, pattern: '\\d{10}', maxlength: 10 })),
    field('Email', input('email', order.customer_email, { type: 'email' })),
    field('Address', input('address', order.customer_address, { required: true, minlength: 3 })),
    field('Address line 2', input('address_2', order.customer_address_2)),
    field('PIN code', input('pincode', order.customer_pincode, { required: true, pattern: '\\d{6}', maxlength: 6 })),
    field('City', input('city', order.customer_city, { required: true })),
    field('State', input('state', order.customer_state, { required: true })),
    field('Country', input('country', order.customer_country ?? 'India', { required: true })),
    field(
      'Also apply to orders',
      input('other_order_ids', null, { pattern: '[\\d,\\s]*', placeholder: '16161617, 16161618' }),
      'Optional: other Shiprocket order IDs, comma-separated',
    ),
    h('div', { class: 'form-footer' }, submit, result.el),
  );
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const values = formValues(form);
    const body: DeliveryAddressRequest = {
      customer_name: values.customer_name,
      phone: values.phone,
      address: values.address,
      address_2: values.address_2 || undefined,
      city: values.city,
      state: values.state,
      country: values.country,
      pincode: values.pincode,
      email: values.email || undefined,
    };
    void withBusy(submit, async () => {
      try {
        await saveAddress(order.id!, parseOrderIds(values.other_order_ids, order.id!), body, onDone);
      } catch (error) {
        result.error(error);
      }
    });
  });
  return form;
}

function pickupForm(order: OrderDetail, pickups: PickupLocation[], onDone: Notify): HTMLElement {
  const result = resultArea();
  const select = pickupSelect('pickup_location', pickups);
  select.value = order.pickup_location ?? select.value;
  const submit = h('button', { type: 'submit', class: 'btn' }, 'Change pickup');
  const form = h('form', { class: 'form-row' }, field('Pickup location', select), submit, result.el);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    void withBusy(submit, async () => {
      try {
        onDone((await changePickupLocation([order.id!], select.value)).message);
      } catch (error) {
        result.error(error);
      }
    });
  });
  return form;
}

// Shiprocket only accepts order edits before a courier is assigned.
export const isEditable = (status: string | null) => /^(NEW|ON HOLD|HOLD|PENDING|INVOICED)$/i.test((status ?? '').trim());

function renderOrder(order: OrderDetail, pickups: PickupLocation[], reload: Notify, onEdit?: (orderId: number) => Promise<void>): HTMLElement {
  const cancelled = (order.status ?? '').toUpperCase().startsWith('CANCEL');
  const editButton = onEdit && isEditable(order.status) ? h('button', { type: 'button', class: 'btn btn-secondary' }, 'Edit order') : null;
  editButton?.addEventListener('click', () => withBusy(editButton, () => onEdit!(order.id!)));
  const cancelButton = h('button', { type: 'button', class: 'btn btn-danger' }, 'Cancel order');
  const cancelResult = resultArea();
  cancelButton.addEventListener('click', () => {
    if (!confirm(`Cancel order #${order.id}? This cannot be undone.`)) return;
    void withBusy(cancelButton, async () => {
      try {
        reload((await cancelOrders([order.id!])).message);
      } catch (error) {
        cancelResult.error(error);
      }
    });
  });

  return h(
    'div',
    { class: 'stack' },
    keyValues([
      ['Shiprocket order', `#${order.id}`],
      ['Order number', dash(order.channel_order_id)],
      ['Status', badge(dash(order.status), cancelled ? 'off' : 'neutral')],
      ['Customer', `${dash(order.customer_name)} · ${dash(order.customer_phone)}`],
      ['Deliver to', [order.customer_address, order.customer_address_2, order.customer_city, order.customer_state, order.customer_pincode].filter(Boolean).join(', ') || '—'],
      ['Pickup location', dash(order.pickup_location)],
      ['Payment', dash(order.payment_method)],
      ['Total', order.total === null ? '—' : `₹${order.total.toFixed(2)}`],
      ['Order date', dash(order.order_date ?? order.created_at)],
    ]),
    table<OrderProduct>(
      [
        { label: 'Product', value: (p) => dash(p.name) },
        { label: 'SKU', value: (p) => dash(p.sku) },
        { label: 'Units', value: (p) => dash(p.quantity), align: 'right' },
        { label: 'Price', value: (p) => (p.selling_price === null ? '—' : `₹${p.selling_price.toFixed(2)}`), align: 'right' },
      ],
      order.products,
      'No products',
    ),
    table<OrderShipment>(
      [
        { label: 'Shipment', value: (s) => dash(s.id) },
        { label: 'AWB', value: (s) => dash(s.awb) },
        { label: 'Courier', value: (s) => dash(s.courier) },
        { label: 'ETD', value: (s) => dash(s.etd) },
      ],
      order.shipments,
      'No shipment yet',
    ),
    cancelled
      ? alertBox('info', 'This order is cancelled.')
      : h(
          'div',
          { class: 'stack' },
          h('h3', {}, 'Change pickup location'),
          pickupForm(order, pickups, reload),
          h('h3', {}, 'Update delivery address'),
          addressForm(order, reload),
          h('div', { class: 'actions' }, editButton, cancelButton),
          cancelResult.el,
        ),
  );
}

// Loads one order and re-renders itself after any action.
export function renderOrderDetail(
  orderId: number,
  pickups: PickupLocation[],
  onChanged: () => void,
  onEdit?: (orderId: number) => Promise<void>,
): HTMLElement {
  const area = resultArea();
  const load = async (notice?: string, kind: 'success' | 'warning' = 'success') => {
    area.loading();
    try {
      const order = await getOrder(orderId);
      area.show(notice ? alertBox(kind, notice) : null, renderOrder(order, pickups, (message, nextKind) => {
        onChanged();
        void load(message, nextKind);
      }, onEdit));
    } catch (error) {
      area.error(error);
    }
  };
  void load();
  return area.el;
}
