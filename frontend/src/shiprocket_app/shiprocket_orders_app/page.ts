import { h, formValues } from '../../core/dom';
import { alertBox, badge, card, dash, field, page, resultArea, table, withBusy } from '../../core/components';
import { listPickupLocations } from '../shiprocket_pickup_app/api';
import type { PickupLocation } from '../shiprocket_pickup_app/types';
import { exportOrders, listOrders } from './api';
import { renderOrderDetail } from './order_detail';
import { renderOrderForm } from './order_form';
import type { OrderList, OrderSummary } from './types';

const PER_PAGE = 10;

export function renderOrdersPage(): HTMLElement {
  let pickups: PickupLocation[] = [];
  let currentPage = 1;
  let search = '';

  const list = resultArea();
  const detailCard = card('Order details');
  detailCard.hidden = true;
  const formArea = resultArea();

  const showDetail = (orderId: number) => {
    detailCard.hidden = false;
    detailCard.replaceChildren(h('h2', {}, 'Order details'), renderOrderDetail(orderId, pickups, () => void loadList()));
    detailCard.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const renderList = (data: OrderList) => {
    const { current_page, total_pages, total } = data.pagination;
    const prev = h('button', { type: 'button', class: 'btn btn-ghost', disabled: current_page <= 1 }, '← Prev');
    const next = h('button', { type: 'button', class: 'btn btn-ghost', disabled: current_page >= total_pages }, 'Next →');
    prev.addEventListener('click', () => void loadList(current_page - 1));
    next.addEventListener('click', () => void loadList(current_page + 1));

    list.show(
      table<OrderSummary>(
        [
          { label: 'Order', value: (o) => h('div', {}, h('strong', {}, `#${dash(o.id)}`), h('div', { class: 'muted' }, dash(o.channel_order_id))) },
          { label: 'Customer', value: (o) => `${dash(o.customer_name)} · ${dash(o.customer_phone)}` },
          { label: 'Items', value: (o) => o.products.map((p) => `${p.name} × ${p.quantity}`).join(', ') || '—' },
          { label: 'Total', value: (o) => (o.total === null ? '—' : `₹${o.total.toFixed(2)}`), align: 'right' },
          { label: 'Payment', value: (o) => dash(o.payment_method) },
          { label: 'Status', value: (o) => badge(dash(o.status), (o.status ?? '').startsWith('CANCEL') ? 'off' : 'neutral') },
          { label: 'Created', value: (o) => dash(o.created_at) },
          {
            label: '',
            value: (o) => {
              const view = h('button', { type: 'button', class: 'btn btn-ghost' }, 'View');
              view.addEventListener('click', () => o.id && showDetail(o.id));
              return view;
            },
          },
        ],
        data.orders,
        search ? `No orders match “${search}”` : 'No orders yet. Create one below.',
      ),
      total > 0 ? h('div', { class: 'actions pager' }, h('span', { class: 'muted' }, `Page ${current_page} of ${total_pages} · ${total} order(s)`), prev, next) : null,
    );
  };

  const loadList = async (pageNumber = currentPage) => {
    currentPage = pageNumber;
    list.loading();
    try {
      renderList(await listOrders({ page: currentPage, per_page: PER_PAGE, search: search || undefined }));
    } catch (error) {
      list.error(error);
    }
  };

  // Search + export toolbar
  const searchButton = h('button', { type: 'submit', class: 'btn' }, 'Search');
  const searchForm = h('form', { class: 'form-row' }, field('Search', h('input', { name: 'search', placeholder: 'Order number or AWB' })), searchButton);
  searchForm.addEventListener('submit', (event) => {
    event.preventDefault();
    search = formValues(searchForm).search;
    void withBusy(searchButton, () => loadList(1));
  });

  const exportResult = resultArea();
  const exportButton = h('button', { type: 'button', class: 'btn btn-secondary' }, 'Export CSV');
  exportButton.addEventListener('click', () => {
    if (!confirm("Shiprocket will email a CSV of all orders to the API user's email. Continue?")) return;
    void withBusy(exportButton, async () => {
      try {
        exportResult.show(alertBox('success', (await exportOrders()).message));
      } catch (error) {
        exportResult.error(error);
      }
    });
  });

  // The create form needs the pickup locations first.
  formArea.loading('Loading pickup locations…');
  listPickupLocations()
    .then((data) => {
      pickups = data.pickup_locations;
      formArea.show(
        pickups.length
          ? renderOrderForm(pickups, (orderId) => {
              void loadList(1);
              if (orderId) showDetail(orderId);
            })
          : alertBox('warning', 'Add a pickup location first; every order needs one.'),
      );
    })
    .catch((error) => formArea.error(error));

  void loadList();

  return page(
    'Orders',
    'Create and manage Shiprocket orders. Creating an order books no courier and costs nothing.',
    card('All orders', h('div', { class: 'actions toolbar' }, searchForm, exportButton), exportResult.el, list.el),
    detailCard,
    card('New order / update order', formArea.el),
  );
}
