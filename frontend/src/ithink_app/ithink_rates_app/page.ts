import { h, formValues } from '../../core/dom';
import { alertBox, badge, button, field, page, resultArea, rupees, table, tabs, withBusy } from '../../core/components';
import { checkPincode, getZoneRates } from './api';
import type { PincodeCourier, ZoneRates } from './types';

const ZONE_NAMES: Record<string, string> = { A: 'Within city', B: 'Within state', C: 'Metro to metro', D: 'Rest of India', E: 'North-East / J&K', F: 'Special' };

function renderRates(data: ZoneRates): HTMLElement {
  type Row = ZoneRates['couriers'][number];
  const cheapest = Object.fromEntries(
    data.zones.map((z) => [z, Math.min(...data.couriers.map((c) => c.rates[z] ?? Infinity))]),
  );
  return table<Row>(
    [
      { label: 'Courier', value: (c) => h('strong', {}, c.courier) },
      ...data.zones.map((z) => ({
        label: `${z} · ${ZONE_NAMES[z] ?? ''}`,
        align: 'right' as const,
        value: (c: Row) => {
          const rate = c.rates[z];
          return rate === null ? '—' : rate === cheapest[z] ? h('strong', { class: 'text-ok' }, rupees(rate)) : rupees(rate);
        },
      })),
    ],
    data.couriers,
    'No rates',
  );
}

function rateCardTab(): HTMLElement {
  const result = resultArea();
  const submit = button('Get rates', { icon: 'search', type: 'submit' });
  const num = (name: string, attrs: Record<string, string | number | boolean> = {}) => h('input', { name, type: 'number', min: 0, step: '0.01', ...attrs });
  const form = h(
    'form',
    { class: 'form-grid' },
    field('Pickup PIN code', h('input', { name: 'from_pincode', required: true, pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, value: '500001' })),
    field('Weight (kg)', num('weight', { required: true, min: 0.01, max: 10, value: 0.5 })),
    field('Order value (₹)', num('product_mrp', { required: true, min: 1, value: 1499 })),
    field('Payment', h('select', { name: 'payment' }, h('option', { value: 'prepaid' }, 'Prepaid'), h('option', { value: 'cod' }, 'Cash on Delivery'))),
    field('Service', h('select', { name: 'service_type' }, h('option', { value: '' }, 'Any'), h('option', { value: 'surface' }, 'Surface'), h('option', { value: 'air' }, 'Air'))),
    field('Type', h('select', { name: 'order_type' }, h('option', { value: 'forward' }, 'Forward'), h('option', { value: 'reverse' }, 'Return'))),
    h('div', { class: 'form-footer actions form-actions' }, submit),
  );
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    void withBusy(submit, async () => {
      result.loading();
      try {
        result.show(h('p', { class: 'muted' }, 'Cheapest per zone in green'), renderRates(await getZoneRates(formValues(form))));
      } catch (error) {
        result.error(error);
      }
    });
  });
  return h('div', { class: 'stack' }, form, result.el);
}

const yesNo = (value: boolean) => badge(value ? 'Yes' : 'No', value ? 'ok' : 'off');

function pincodeTab(): HTMLElement {
  const result = resultArea();
  const submit = button('Check', { icon: 'search', type: 'submit' });
  const form = h('form', { class: 'form-row' }, field('PIN code', h('input', { name: 'pincode', required: true, pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, placeholder: '560038' })), submit);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    void withBusy(submit, async () => {
      result.loading();
      try {
        const data = await checkPincode(formValues(form).pincode);
        result.show(
          data.serviceable
            ? table<PincodeCourier>(
                [
                  { label: 'Courier', value: (c) => h('strong', {}, c.courier) },
                  { label: 'Prepaid', value: (c) => yesNo(c.prepaid) },
                  { label: 'COD', value: (c) => yesNo(c.cod) },
                  { label: 'Pickup', value: (c) => yesNo(c.pickup) },
                  { label: 'Area', value: (c) => [c.district, c.sort_code].filter(Boolean).join(' · ') || '—' },
                ],
                data.couriers,
              )
            : alertBox('warning', data.message ?? `${data.pincode} is not serviceable`),
        );
      } catch (error) {
        result.error(error);
      }
    });
  });
  return h('div', { class: 'stack' }, form, result.el);
}

export function renderIThinkRatesPage(): HTMLElement {
  return page(
    'Pincode & rates',
    h('section', { class: 'card' }, tabs([
      { label: 'Rate card', render: rateCardTab },
      { label: 'Pincode check', render: pincodeTab },
    ])),
  );
}
