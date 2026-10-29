import { h, formValues } from '../../core/dom';
import { alertBox, button, dash, field, keyValues, openModal, page, resultArea, rupees, table, tabs, withBusy } from '../../core/components';
import { daysAgo, isoDate } from '../ithink_types';
import { getStoreOrderDetails, listPlatforms, listStoreOrders, listStores } from './api';
import type { Store, StoreOrder } from './types';

function storesTab(): HTMLElement {
  const area = resultArea();
  area.loading();
  listStores()
    .then((d) =>
      area.show(
        table<Store>(
          [
            { label: 'Store', value: (s) => h('div', {}, h('strong', {}, dash(s.name)), h('div', { class: 'muted' }, `ID ${dash(s.id)}`)) },
            { label: 'Platform', value: (s) => dash(s.platform) },
            { label: 'Mobile', value: (s) => dash(s.mobile) },
            { label: 'Email', value: (s) => dash(s.email) },
            { label: 'Website', value: (s) => dash(s.website) },
          ],
          d.stores,
          'No stores connected',
        ),
      ),
    )
    .catch((error) => area.error(error));
  return area.el;
}

function showStoreOrder(platformId: number, orderNumber: string): void {
  openModal(`Store order ${orderNumber}`, () => {
    const area = resultArea();
    area.loading();
    getStoreOrderDetails(platformId, [orderNumber])
      .then((d) => {
        const o: StoreOrder | undefined = d.orders[0];
        area.show(
          o
            ? keyValues([
                ['Order', h('strong', {}, dash(o.order_number))],
                ['AWB', dash(o.awb)],
                ['Date', dash(o.order_date)],
                ['Total', rupees(o.total_amount)],
                ['Customer', `${dash(o.customer_name)} · ${dash(o.customer_phone)}`],
                ['Payment', dash(o.payment_mode)],
                ['Deliver to', `${dash(o.customer_address)} ${o.customer_pincode ?? ''}`],
                ['Items', o.products.map((p) => `${p.name} × ${p.quantity}`).join(', ') || '—'],
              ])
            : alertBox('warning', 'Order not found'),
        );
      })
      .catch((error) => area.error(error));
    return area.el;
  }, 'md');
}

function storeOrdersTab(): HTMLElement {
  const result = resultArea();
  const platform = h('select', { name: 'platform_id', required: true }, h('option', { value: '' }, 'Loading…'));
  listPlatforms()
    .then((list) => platform.replaceChildren(...list.map((p) => h('option', { value: p.id }, p.name))))
    .catch((error) => result.error(error));
  const submit = button('Find orders', { icon: 'search', type: 'submit' });
  const form = h(
    'form',
    { class: 'form-row' },
    field('Channel', platform),
    field('From', h('input', { name: 'start_date', type: 'date', required: true, value: daysAgo(30) })),
    field('To', h('input', { name: 'end_date', type: 'date', required: true, value: isoDate(new Date()) })),
    submit,
  );
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const v = formValues(form);
    const platformId = Number(v.platform_id);
    void withBusy(submit, async () => {
      try {
        const d = await listStoreOrders(platformId, v.start_date, v.end_date);
        result.show(
          d.total
            ? h('div', { class: 'tags' }, ...d.order_numbers.map((n) => h('button', { type: 'button', class: 'tab', onclick: () => showStoreOrder(platformId, n) }, n)))
            : alertBox('info', d.message ?? 'No orders'),
        );
      } catch (error) {
        result.error(error);
      }
    });
  });
  return h('div', { class: 'stack' }, form, result.el);
}

export function renderIThinkStorePage(): HTMLElement {
  return page(
    'Stores',
    h('section', { class: 'card' }, tabs([
      { label: 'Connected stores', render: storesTab },
      { label: 'Store orders', render: storeOrdersTab },
    ])),
  );
}
