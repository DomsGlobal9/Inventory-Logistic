import { h, formValues } from '../../core/dom';
import { alertBox, badge, dash, field, openModal, page, resultArea, table, withBusy } from '../../core/components';
import { listPickupLocations } from '../shiprocket_pickup_app/api';
import type { PickupLocation } from '../shiprocket_pickup_app/types';
import { exportOrders, getOrder, listOrders } from './api';
import { isEditable, renderOrderDetail } from './order_detail';
import { renderOrderForm } from './order_form';
import type { OrderList, OrderStatusGroup, OrderSummary } from './types';

const PER_PAGE = 10;

const STATUS_TABS: { value: OrderStatusGroup | ''; label: string }[] = [
  { value: '', label: 'All' },
  { value: 'new', label: 'New' },
  { value: 'on_hold', label: 'On hold' },
  { value: 'ready_to_ship', label: 'Ready to ship' },
  { value: 'pickup_scheduled', label: 'Pickup scheduled' },
  { value: 'in_transit', label: 'In transit' },
  { value: 'delivered', label: 'Delivered' },
  { value: 'cancelled', label: 'Cancelled' },
  { value: 'rto', label: 'RTO' },
  { value: 'returns', label: 'Returns' },
];

const statusBadge = (status: string | null) => {
  const s = (status ?? '').toUpperCase();
  return badge(dash(status), s.startsWith('CANCEL') || s.startsWith('RTO') ? 'off' : s === 'DELIVERED' ? 'ok' : 'neutral');
};

export function renderOrdersPage(): HTMLElement {
  let pickups: PickupLocation[] = [];
  let currentPage = 1;
  let search = '';
  let status: OrderStatusGroup | '' = '';

  const notice = resultArea();
  const list = resultArea();

  // ---------- Detail, create and edit (all in popups) ----------

  const showDetail = (orderId: number) =>
    openModal(`Order #${orderId}`, (close) =>
      renderOrderDetail(orderId, pickups, () => void loadList(), async (id) => {
        close();
        await openEdit(id);
      }),
    );

  // After create / edit: close the popup, show the message, refresh the list and open the order.
  const afterSave = (close: () => void) => (orderId: number | null, message: string) => {
    close();
    notice.show(alertBox('success', message));
    void loadList(1);
    if (orderId) showDetail(orderId);
  };

  const openCreate = () => {
    if (!pickups.length) {
      notice.show(alertBox('warning', 'Add a pickup location first; every order needs one.'));
      return;
    }
    openModal('Create order', (close) => renderOrderForm(pickups, afterSave(close)));
  };

  async function openEdit(orderId: number) {
    try {
      const order = await getOrder(orderId);
      openModal(`Edit order #${order.id}`, (close) => renderOrderForm(pickups, afterSave(close), order));
    } catch (error) {
      notice.error(error);
    }
  }

  // ---------- List ----------

  const renderList = (data: OrderList) => {
    const { current_page, total_pages, total } = data.pagination;
    const prev = h('button', { type: 'button', class: 'btn btn-ghost', disabled: current_page <= 1 }, '← Prev');
    const next = h('button', { type: 'button', class: 'btn btn-ghost', disabled: current_page >= total_pages }, 'Next →');
    prev.addEventListener('click', () => void loadList(current_page - 1));
    next.addEventListener('click', () => void loadList(current_page + 1));

    const actions = (o: OrderSummary) => {
      const view = h('button', { type: 'button', class: 'btn btn-ghost btn-sm' }, 'View');
      view.addEventListener('click', () => o.id && showDetail(o.id));
      const edit = isEditable(o.status) ? h('button', { type: 'button', class: 'btn btn-secondary btn-sm' }, 'Edit') : null;
      edit?.addEventListener('click', () => o.id && withBusy(edit, () => openEdit(o.id!)));
      return h('div', { class: 'row-actions' }, view, edit);
    };

    const tabLabel = STATUS_TABS.find((t) => t.value === status)?.label ?? '';
    list.show(
      table<OrderSummary>(
        [
          { label: 'Order', value: (o) => h('div', {}, h('strong', {}, `#${dash(o.id)}`), h('div', { class: 'muted' }, dash(o.channel_order_id))) },
          { label: 'Date', value: (o) => dash(o.created_at) },
          { label: 'Customer', value: (o) => h('div', {}, dash(o.customer_name), h('div', { class: 'muted' }, dash(o.customer_phone))) },
          { label: 'Items', value: (o) => o.products.map((p) => `${p.name} × ${p.quantity}`).join(', ') || '—' },
          { label: 'Total', value: (o) => (o.total === null ? '—' : `₹${o.total.toFixed(2)}`), align: 'right' },
          { label: 'Payment', value: (o) => dash(o.payment_method) },
          { label: 'Status', value: (o) => statusBadge(o.status) },
          { label: 'Actions', value: actions },
        ],
        data.orders,
        search ? `No orders match “${search}”` : status ? `No ${tabLabel.toLowerCase()} orders` : 'No orders yet. Click “+ Create order” to add one.',
      ),
      total > 0 ? h('div', { class: 'actions pager' }, h('span', { class: 'muted' }, `Page ${current_page} of ${total_pages} · ${total} order(s)`), prev, next) : null,
    );
  };

  const loadList = async (pageNumber = currentPage) => {
    currentPage = pageNumber;
    list.loading();
    try {
      renderList(await listOrders({ page: currentPage, per_page: PER_PAGE, search: search || undefined, status: status || undefined }));
    } catch (error) {
      list.error(error);
    }
  };

  // ---------- Toolbar: status tabs, search, create, export ----------

  const tabs = STATUS_TABS.map((t) => {
    const tab = h('button', { type: 'button', class: 'tab', 'aria-pressed': String(t.value === status) }, t.label);
    tab.addEventListener('click', () => {
      status = t.value;
      tabs.forEach((other, i) => other.setAttribute('aria-pressed', String(STATUS_TABS[i].value === status)));
      void loadList(1);
    });
    return tab;
  });

  const searchButton = h('button', { type: 'submit', class: 'btn btn-ghost' }, 'Search');
  const searchForm = h('form', { class: 'form-row' }, field('Search', h('input', { name: 'search', type: 'search', placeholder: 'Order number or AWB' })), searchButton);
  searchForm.addEventListener('submit', (event) => {
    event.preventDefault();
    search = formValues(searchForm).search;
    void withBusy(searchButton, () => loadList(1));
  });

  const createButton = h('button', { type: 'button', class: 'btn', disabled: true }, '+ Create order');
  createButton.addEventListener('click', openCreate);

  const exportButton = h('button', { type: 'button', class: 'btn btn-secondary' }, 'Export CSV');
  exportButton.addEventListener('click', () => {
    if (!confirm("Shiprocket will email a CSV of all orders to the API user's email. Continue?")) return;
    void withBusy(exportButton, async () => {
      try {
        notice.show(alertBox('success', (await exportOrders()).message));
      } catch (error) {
        notice.error(error);
      }
    });
  });

  // The create/edit forms need the pickup locations.
  listPickupLocations()
    .then((data) => {
      pickups = data.pickup_locations;
      createButton.disabled = false;
    })
    .catch((error) => notice.error(error));

  void loadList();

  return page(
    'Orders',
    'Create, edit and track Shiprocket orders. Creating or editing an order books no courier and costs nothing.',
    h(
      'section',
      { class: 'card' },
      h('div', { class: 'card-header' }, h('h2', {}, 'All orders'), h('div', { class: 'row-actions' }, exportButton, createButton)),
      h('div', { class: 'tabs', role: 'group', 'aria-label': 'Filter by status' }, ...tabs),
      searchForm,
      notice.el,
      list.el,
    ),
  );
}
