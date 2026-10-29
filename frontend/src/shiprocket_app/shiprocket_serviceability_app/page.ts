import { h, formValues } from '../../core/dom';
import { alertBox, badge, button, card, dash, field, page, resultArea, rupees, table, withBusy } from '../../core/components';
import { checkServiceability } from './api';
import type { CourierOption, ServiceabilityQuery, ServiceabilityResult } from './types';


function renderResult(data: ServiceabilityResult): HTMLElement {
  if (!data.serviceable) return alertBox('warning', `Not serviceable: ${data.message}`);

  const tags = (c: CourierOption) =>
    h(
      'span',
      { class: 'tags' },
      c.is_recommended ? badge('Recommended', 'ok') : null,
      c.courier_company_id === data.cheapest_courier_id ? badge('Cheapest') : null,
      c.courier_company_id === data.fastest_courier_id ? badge('Fastest') : null,
    );

  return h(
    'div',
    { class: 'stack' },
    alertBox('success', `${data.message} · ${data.pickup_postcode} → ${data.delivery_postcode}`),
    table<CourierOption>(
      [
        { label: 'Courier', value: (c) => h('div', {}, h('strong', {}, c.courier_name), h('div', { class: 'muted' }, `ID ${c.courier_company_id}`), tags(c)) },
        { label: 'Total rate', value: (c) => h('strong', {}, rupees(c.rate)), align: 'right' },
        { label: 'Freight', value: (c) => rupees(c.freight_charge), align: 'right' },
        { label: 'COD charge', value: (c) => rupees(c.cod_charges), align: 'right' },
        { label: 'RTO charge', value: (c) => rupees(c.rto_charges), align: 'right' },
        { label: 'Delivery', value: (c) => `${dash(c.estimated_delivery_days)} day(s) · ${dash(c.etd)}` },
        { label: 'Mode', value: (c) => dash(c.mode) },
        { label: 'COD', value: (c) => (c.cod_available ? 'Yes' : 'No') },
        { label: 'Rating', value: (c) => dash(c.rating), align: 'right' },
      ],
      data.couriers,
    ),
    data.blocked_couriers.length
      ? h('p', { class: 'muted' }, `Blocked: ${data.blocked_couriers.map((b) => `${dash(b.courier_name)} (${dash(b.block_reason)})`).join(', ')}`)
      : null,
  );
}

function toQuery(values: Record<string, string>, form: HTMLFormElement): ServiceabilityQuery {
  const checked = (name: string) => (form.elements.namedItem(name) as HTMLInputElement).checked;
  return {
    pickup_postcode: values.pickup_postcode,
    delivery_postcode: values.delivery_postcode,
    order_id: values.order_id || undefined,
    cod: values.order_id && !values.weight ? undefined : values.payment === 'cod',
    weight: values.weight || undefined,
    length: values.length || undefined,
    breadth: values.breadth || undefined,
    height: values.height || undefined,
    declared_value: values.declared_value || undefined,
    mode: (values.mode || undefined) as ServiceabilityQuery['mode'],
    is_return: checked('is_return') || undefined,
    only_local: checked('only_local') || undefined,
  };
}

const pin = (name: string, placeholder: string) =>
  h('input', { name, required: true, pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, placeholder });
const num = (name: string, placeholder: string, step = '0.01') =>
  h('input', { name, type: 'number', min: 0, step, placeholder });

export function renderServiceabilityPage(): HTMLElement {
  const result = resultArea();
  const submit = button('Check couriers', { icon: 'search', type: 'submit' });

  const form = h(
    'form',
    { class: 'form-grid' },
    field('Pickup PIN code', pin('pickup_postcode', '500001')),
    field('Delivery PIN code', pin('delivery_postcode', '560001')),
    field('Payment', h('select', { name: 'payment' }, h('option', { value: 'prepaid' }, 'Prepaid'), h('option', { value: 'cod' }, 'Cash on Delivery'))),
    field('Weight (kg)', h('input', { name: 'weight', type: 'number', min: 0.01, step: '0.01', value: '0.5' })),
    field('Length (cm)', num('length', 'optional', '1')),
    field('Breadth (cm)', num('breadth', 'optional', '1')),
    field('Height (cm)', num('height', 'optional', '1')),
    field('Order value (₹)', num('declared_value', 'Needed for returns')),
    field('Mode', h('select', { name: 'mode' }, h('option', { value: '' }, 'Any'), h('option', { value: 'Surface' }, 'Surface'), h('option', { value: 'Air' }, 'Air'))),
    field('Shiprocket order ID', h('input', { name: 'order_id', inputmode: 'numeric', placeholder: 'Instead of payment + weight' })),
    h(
      'div',
      { class: 'checks' },
      h('label', {}, h('input', { type: 'checkbox', name: 'is_return' }), ' Return shipment'),
      h('label', {}, h('input', { type: 'checkbox', name: 'only_local' }), ' Hyperlocal only'),
    ),
    h('div', { class: 'form-footer actions form-actions' }, submit),
  );

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const query = toQuery(formValues(form), form);
    couriers.hidden = false;
    void withBusy(submit, async () => {
      result.loading('Asking Shiprocket…');
      try {
        result.show(renderResult(await checkServiceability(query)));
      } catch (error) {
        result.error(error);
      }
    });
  });

  const couriers = card('Available couriers', result.el);
  couriers.hidden = true; // shown after the first check
  return page('Courier serviceability', card('Shipment', form), couriers);
}
