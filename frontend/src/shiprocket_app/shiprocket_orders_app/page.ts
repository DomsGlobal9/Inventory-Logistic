import { ask } from '../../core/ui';
import { h } from '../../core/dom';
import { alertBox, badge, button, dash, editButton, openModal, page, panel, resultArea, rupees, searchBox, table, viewButton, withBusy } from '../../core/components';
import { pager } from '../../core/pagination';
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

export const statusBadge = (status: string | null) => {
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
    const actions = (o: OrderSummary) =>
      h(
        'div',
        { class: 'row-actions' },
        viewButton(() => o.id && showDetail(o.id)),
        isEditable(o.status) ? editButton((b) => o.id && withBusy(b, () => openEdit(o.id!))) : null,
      );

    const tabLabel = STATUS_TABS.find((t) => t.value === status)?.label ?? '';
    list.show(
      table<OrderSummary>(
        [
          { label: 'Order', value: (o) => h('div', {}, h('strong', {}, `#${dash(o.id)}`), h('div', { class: 'muted' }, dash(o.channel_order_id))) },
          { label: 'Date', value: (o) => dash(o.created_at) },
          { label: 'Customer', value: (o) => h('div', {}, dash(o.customer_name), h('div', { class: 'muted' }, dash(o.customer_phone))) },
          { label: 'Items', value: (o) => o.products.map((p) => `${p.name} × ${p.quantity}`).join(', ') || '—', wrap: true },
          { label: 'Total', value: (o) => rupees(o.total), align: 'right' },
          { label: 'Payment', value: (o) => dash(o.payment_method) },
          { label: 'Status', value: (o) => statusBadge(o.status) },
          { label: '', value: actions, align: 'right' },
        ],
        data.orders,
        search ? `No orders match “${search}”` : status ? `No ${tabLabel.toLowerCase()} orders` : 'No orders yet',
      ),
      pager(data.pagination, (p) => void loadList(p), 'order'),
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

  // ---------- Toolbar: status filter, search, create, export ----------

  const filters = STATUS_TABS.map((t) => {
    const pill = h('button', { type: 'button', class: 'tab', 'aria-pressed': String(t.value === status) }, t.label);
    pill.addEventListener('click', () => {
      status = t.value;
      filters.forEach((other, i) => other.setAttribute('aria-pressed', String(STATUS_TABS[i].value === status)));
      void loadList(1);
    });
    return pill;
  });

  const searchForm = searchBox('Search order number or AWB', (text) => {
    search = text;
    return loadList(1);
  });

  const createButton = button('Create order', { icon: 'plus', disabled: true, onClick: openCreate });
  const exportButton = button('Export', {
    icon: 'download',
    variant: 'secondary',
    onClick: async (b) => {
      if (!await ask("Shiprocket will email a CSV of all orders to the API user's email. Continue?")) return;
      void withBusy(b, async () => {
        try {
          notice.show(alertBox('success', (await exportOrders()).message));
        } catch (error) {
          notice.error(error);
        }
      });
    },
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
    panel(
      'All orders',
      [searchForm, exportButton, createButton],
      h('div', { class: 'tabs', role: 'group', 'aria-label': 'Filter by status' }, ...filters),
      notice.el,
      list.el,
    ),
  );
}
