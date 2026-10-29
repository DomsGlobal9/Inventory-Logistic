import { h } from '../../core/dom';
import { alertBox, badge, button, dash, openModal, page, panel, resultArea, rupees, table } from '../../core/components';
import { pager } from '../../core/pagination';
import { listPickupLocations } from '../shiprocket_pickup_app/api';
import type { PickupLocation } from '../shiprocket_pickup_app/types';
import type { OrderSummary } from '../shiprocket_orders_app/types';
import { listReturns } from './api';
import { renderReturnForm } from './return_form';

export function renderReturnsPage(): HTMLElement {
  let pickups: PickupLocation[] = [];
  const notice = resultArea();
  const list = resultArea();

  const load = async (pageNumber = 1) => {
    list.loading();
    try {
      const data = await listReturns(pageNumber);
      list.show(
        table<OrderSummary>(
          [
            { label: 'Return', value: (r) => h('div', {}, h('strong', {}, `#${dash(r.id)}`), h('div', { class: 'muted' }, dash(r.channel_order_id))) },
            { label: 'Date', value: (r) => dash(r.created_at) },
            { label: 'Customer', value: (r) => dash(r.customer_name) },
            { label: 'Items', value: (r) => r.products.map((p) => `${p.name} × ${p.quantity}`).join(', ') || '—', wrap: true },
            { label: 'Value', value: (r) => rupees(r.total), align: 'right' },
            { label: 'Status', value: (r) => badge(dash(r.status)) },
          ],
          data.returns,
          'No returns yet',
        ),
        pager(data.pagination, (p) => void load(p), 'return'),
      );
    } catch (error) {
      list.error(error);
    }
  };

  const createButton = button('Create return', {
    icon: 'plus',
    disabled: true,
    onClick: () =>
      openModal('Create return', (close) =>
        renderReturnForm(pickups, (message) => {
          close();
          notice.show(alertBox('success', message));
          void load(1);
        }),
      ),
  });

  listPickupLocations()
    .then((data) => {
      pickups = data.pickup_locations;
      createButton.disabled = pickups.length === 0;
    })
    .catch((error) => notice.error(error));
  void load();

  return page('Returns', panel('All returns', [createButton], notice.el, list.el));
}
