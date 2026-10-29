import { h, formValues } from '../core/dom';
import { alertBox, badge, button, card, dash, field, page, resultArea, rupees, table, withBusy } from '../core/components';
import { getQuotes } from './api';
import type { ProviderResult, Quote, QuoteQuery, QuoteResponse } from './types';

const PARTNER_NAMES: Record<string, string> = { shiprocket: 'Shiprocket', ithink: 'iThink' };
const partner = (code: string) => PARTNER_NAMES[code] ?? code;
const same = (a: Quote | null, b: Quote) => !!a && a.provider === b.provider && a.courier_id === b.courier_id;

function providerChips(providers: ProviderResult[]): HTMLElement {
  return h(
    'div',
    { class: 'tags' },
    ...providers.map((p) =>
      badge(
        p.status === 'ok' ? `${partner(p.provider)} · ${p.quotes} courier(s) · ${p.duration_ms} ms` : `${partner(p.provider)} · ${p.status}${p.message ? `: ${p.message}` : ''}`,
        p.status === 'ok' ? 'ok' : 'off',
      ),
    ),
  );
}

function renderResult(data: QuoteResponse): HTMLElement {
  if (!data.serviceable) {
    return h('div', { class: 'stack' }, alertBox('warning', `No courier delivers ${data.pickup_postcode} → ${data.delivery_postcode}.`), providerChips(data.providers));
  }
  const tags = (q: Quote) =>
    h('span', { class: 'tags' }, same(data.cheapest, q) ? badge('Cheapest', 'ok') : null, same(data.fastest, q) ? badge('Fastest') : null);

  return h(
    'div',
    { class: 'stack' },
    providerChips(data.providers),
    table<Quote>(
      [
        { label: 'Partner', value: (q) => badge(partner(q.provider)) },
        { label: 'Courier', value: (q) => h('div', {}, h('strong', {}, q.courier_name), tags(q)) },
        { label: 'Total rate', value: (q) => h('strong', {}, rupees(q.rate)), align: 'right' },
        { label: 'Freight', value: (q) => rupees(q.freight_charge), align: 'right' },
        { label: 'COD charge', value: (q) => rupees(q.cod_charges), align: 'right' },
        { label: 'Delivery', value: (q) => `${dash(q.estimated_delivery_days)} day(s)${q.etd ? ` · ${q.etd}` : ''}` },
        { label: 'Mode', value: (q) => dash(q.mode) },
      ],
      data.quotes,
    ),
  );
}

const pin = (name: string, value: string) =>
  h('input', { name, required: true, pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, value });
const num = (name: string, attrs: Record<string, string | number | boolean> = {}) =>
  h('input', { name, type: 'number', min: 0, step: '0.01', ...attrs });

export function renderQuotesPage(): HTMLElement {
  const result = resultArea();
  const submit = button('Compare rates', { icon: 'search', type: 'submit' });

  const form = h(
    'form',
    { class: 'form-grid' },
    field('Pickup PIN code', pin('pickup_postcode', '500001')),
    field('Delivery PIN code', pin('delivery_postcode', '560038')),
    field('Weight (kg)', num('weight', { required: true, min: 0.01, value: 0.5 })),
    field('Order value (₹)', num('declared_value', { required: true, min: 1, value: 1499 })),
    field('Payment', h('select', { name: 'payment' }, h('option', { value: 'prepaid' }, 'Prepaid'), h('option', { value: 'cod' }, 'Cash on Delivery'))),
    field('Mode', h('select', { name: 'mode' }, h('option', { value: '' }, 'Any'), h('option', { value: 'Surface' }, 'Surface'), h('option', { value: 'Air' }, 'Air'))),
    field('Length (cm)', num('length', { placeholder: 'optional' })),
    field('Breadth (cm)', num('breadth', { placeholder: 'optional' })),
    field('Height (cm)', num('height', { placeholder: 'optional' })),
    h('div', { class: 'form-footer actions form-actions' }, submit),
  );

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const v = formValues(form);
    const query: QuoteQuery = {
      pickup_postcode: v.pickup_postcode,
      delivery_postcode: v.delivery_postcode,
      weight: v.weight,
      cod: v.payment === 'cod',
      declared_value: v.declared_value || undefined,
      length: v.length || undefined,
      breadth: v.breadth || undefined,
      height: v.height || undefined,
      mode: (v.mode || undefined) as QuoteQuery['mode'],
    };
    couriers.hidden = false;
    void withBusy(submit, async () => {
      result.loading('Asking all delivery partners…');
      try {
        result.show(renderResult(await getQuotes(query)));
      } catch (error) {
        result.error(error);
      }
    });
  });

  const couriers = card('Couriers', result.el);
  couriers.hidden = true; // shown after the first search
  return page('Compare rates', card('Shipment', form), couriers);
}
