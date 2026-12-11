import { ask } from '../../core/ui';
import { h, formValues } from '../../core/dom';
import {
  alertBox, badge, button, dash, field, iconButton, keyValues, openModal, page, panel, resultArea, rupees, searchBox, table, tabs, viewButton, withBusy,
} from '../../core/components';
import { pager } from '../../core/pagination';
import { daysAgo, isoDate, type Product } from '../ithink_types';
import { cancelOrders, countOrders, listAwbs, listOrders, updatePayment } from './api';
import { renderIThinkOrderForm, type OrderFormMode } from './order_form';
import { showTracking, trackingBadge } from './tracking';
import type { Order } from './types';

const isCod = (o: Order) => (o.payment_mode ?? '').toLowerCase() === 'cod';

function orderDetail(o: Order, onChanged: (message: string) => void): HTMLElement {
  const actionResult = resultArea();
  const paymentButton = o.awb && isCod(o)
    ? button('Mark as prepaid', {
        icon: 'wallet', variant: 'secondary', small: true,
        onClick: async (b) => {
          if (!await ask(`Change ${o.awb} from COD to prepaid?`)) return;
          void withBusy(b, async () => {
            try {
              onChanged((await updatePayment(o.awb!)).message);
            } catch (error) {
              actionResult.error(error);
            }
          });
        },
      })
    : null;
  const trackButton = o.awb ? button('Track', { icon: 'route', variant: 'secondary', small: true, onClick: () => showTracking(o.awb!) }) : null;
  const c = o.charges;
  return h(
    'div',
    { class: 'stack' },
    h('div', { class: 'actions form-actions' }, trackButton, paymentButton),
    actionResult.el,
    tabs([
      {
        label: 'Details',
        render: () =>
          keyValues([
            ['AWB', h('strong', {}, dash(o.awb))],
            ['Status', badge(dash(o.status))],
            ['Courier', dash(o.courier)],
            ['Payment', dash(o.payment_mode)],
            ['Customer', `${dash(o.customer_name)} · ${dash(o.customer_phone)}`],
            ['Total', rupees(o.total_amount)],
            ['Deliver to', `${dash(o.customer_address)} ${o.customer_pincode ?? ''}`],
            ['Expected delivery', dash(o.expected_delivery_date)],
            ['Order date', dash(o.order_date)],
            ['Last scan', dash(o.last_scan_at)],
            ['Pickup / return warehouse', `${dash(o.pickup_address_id)} / ${dash(o.return_address_id)}`],
            ['COD remittance', rupees(o.remittance_amount)],
          ]),
      },
      {
        label: `Items (${o.products.length})`,
        render: () =>
          table<Product>(
            [
              { label: 'Product', value: (p) => dash(p.name), wrap: true },
              { label: 'SKU', value: (p) => dash(p.sku) },
              { label: 'Units', value: (p) => dash(p.quantity), align: 'right' },
              { label: 'Price', value: (p) => rupees(p.price), align: 'right' },
            ],
            o.products,
            'No items',
          ),
      },
      {
        label: 'Charges',
        render: () =>
          c
            ? keyValues([
                ['State', c.billed ? badge('Billed', 'ok') : badge('Estimated')],
                ['Total', h('strong', {}, rupees(c.total))],
                ['Forward', rupees(c.forward)],
                ['RTO', rupees(c.rto)],
                ['COD fee', rupees(c.cod)],
                ['GST', rupees(c.gst)],
                ['Zone', dash(c.zone)],
                ['Charged weight', c.weight === null ? '—' : `${c.weight}`],
              ])
            : alertBox('info', 'No charges yet'),
      },
    ]),
  );
}

function ordersTab(notice: ReturnType<typeof resultArea>, count: HTMLElement): { el: HTMLElement; reload: () => void } {
  const list = resultArea();
  let currentPage = 1;
  let search = '';
  const from = h('input', { type: 'date', value: daysAgo(30), 'aria-label': 'From date' });
  const to = h('input', { type: 'date', value: isoDate(new Date()), 'aria-label': 'To date' });

  const cancel = (o: Order) => async (b: HTMLButtonElement) => {
    if (!await ask(`Cancel ${o.awb}? Works only before the courier picks it up.`)) return;
    void withBusy(b, async () => {
      try {
        const r = await cancelOrders([o.awb!]);
        notice.show(alertBox(r.success ? 'success' : 'warning', [r.message, ...r.results.filter((x) => x.remark).map((x) => `${x.key}: ${x.remark}`)].join(' · ')));
        void load(currentPage);
      } catch (error) {
        notice.error(error);
      }
    });
  };

  const load = async (pageNumber = 1) => {
    currentPage = pageNumber;
    list.loading();
    // A search term that looks like an AWB (digits/letters, 8+) is sent as AWB, anything else as order number.
    const isAwb = /^[A-Za-z0-9]{8,}$/.test(search) && /\d{6,}/.test(search);
    try {
      const data = await listOrders({
        start_date: from.value, end_date: to.value, page: pageNumber,
        awb_numbers: search && isAwb ? search : undefined, order_no: search && !isAwb ? search : undefined,
      });
      list.show(
        table<Order>(
          [
            { label: 'AWB / order', value: (o) => h('div', {}, h('strong', {}, dash(o.awb)), h('div', { class: 'muted' }, dash(o.order_number))) },
            { label: 'Date', value: (o) => dash(o.order_date) },
            { label: 'Customer', value: (o) => h('div', {}, dash(o.customer_name), h('div', { class: 'muted' }, dash(o.customer_pincode))) },
            { label: 'Items', value: (o) => o.products.map((p) => `${p.name} × ${p.quantity}`).join(', ') || '—', wrap: true },
            { label: 'Total', value: (o) => rupees(o.total_amount), align: 'right' },
            { label: 'Courier', value: (o) => dash(o.courier) },
            { label: 'Status', value: (o) => trackingBadge(o.status, (o.status ?? '').toLowerCase() === 'delivered' ? 'DL' : null) },
            {
              label: '',
              align: 'right',
              value: (o) =>
                h(
                  'div',
                  { class: 'row-actions' },
                  viewButton(() =>
                    openModal(`Order ${dash(o.order_number)}`, (close) =>
                      orderDetail(o, (message) => {
                        close();
                        notice.show(alertBox('success', message));
                        void load(currentPage);
                      }),
                    ),
                  ),
                  o.awb ? iconButton('route', 'Track', { onClick: () => showTracking(o.awb!) }) : null,
                  o.awb ? iconButton('ban', 'Cancel', { variant: 'danger', onClick: cancel(o) }) : null,
                ),
            },
          ],
          data.orders,
          search ? `No orders match “${search}”` : 'No orders in these dates',
        ),
        pager(
          { total: data.pagination.count, count: data.pagination.count, per_page: data.pagination.per_page, current_page: data.pagination.page,
            total_pages: data.pagination.page + (data.pagination.has_next ? 1 : 0), has_next: data.pagination.has_next, total_known: false },
          (p) => void load(p),
          'order',
        ),
      );
    } catch (error) {
      list.error(error);
    }
    countOrders(from.value, to.value)
      .then((c) => (count.textContent = `${c.total} in range`))
      .catch(() => (count.textContent = '—'));
  };

  from.addEventListener('change', () => void load(1));
  to.addEventListener('change', () => void load(1));
  const searchForm = searchBox('Search AWB or order number', (text) => {
    search = text;
    return load(1);
  });
  void load();
  return {
    el: h('div', { class: 'stack' }, h('div', { class: 'toolbar' }, searchForm, h('div', { class: 'row-actions' }, from, to)), list.el),
    reload: () => void load(1),
  };
}

function awbsTab(): HTMLElement {
  const result = resultArea();
  const submit = button('Find AWBs', { icon: 'search', type: 'submit' });
  const form = h(
    'form',
    { class: 'form-row' },
    field('Date', h('input', { name: 'date', type: 'date', required: true, value: isoDate(new Date()) })),
    field('From time', h('input', { name: 'time', type: 'time', required: true, value: '10:00' })),
    submit,
  );
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const v = formValues(form);
    const start = new Date(`${v.date}T${v.time}:00`);
    const end = new Date(start.getTime() + 30 * 60_000);
    const fmt = (d: Date) => `${isoDate(d)}T${d.toTimeString().slice(0, 8)}`;
    void withBusy(submit, async () => {
      try {
        const data = await listAwbs(fmt(start), fmt(end));
        result.show(
          data.total
            ? h('div', { class: 'tags' }, ...data.awbs.map((a) => h('button', { type: 'button', class: 'tab', onclick: () => showTracking(a) }, a)))
            : alertBox('info', data.message ?? 'No AWBs in this window'),
        );
      } catch (error) {
        result.error(error);
      }
    });
  });
  return h('div', { class: 'stack' }, form, result.el);
}

export function renderIThinkOrdersPage(): HTMLElement {
  const notice = resultArea();
  const count = badge('…');
  const orders = ordersTab(notice, count);

  const open = (mode: OrderFormMode) =>
    openModal(mode === 'create' ? 'Book courier (charged)' : 'Sync order (no courier)', (close) =>
      renderIThinkOrderForm(mode, (message) => {
        close();
        notice.show(alertBox('success', message));
        orders.reload();
      }),
    );

  return page(
    'iThink orders',
    panel(
      'Orders',
      [count, button('Sync order', { icon: 'plus', variant: 'secondary', onClick: () => open('sync') }), button('Book courier', { icon: 'truck', onClick: () => open('create') })],
      notice.el,
      tabs([
        { label: 'Orders', render: () => orders.el },
        { label: 'AWBs by time', render: awbsTab },
      ]),
    ),
  );
}
