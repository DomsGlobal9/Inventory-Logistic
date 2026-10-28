import { h } from '../../core/dom';
import { badge, card, dash, keyValues, openModal, page, resultArea, table } from '../../core/components';
import { pager } from '../../core/pagination';
import { getShipment, listShipments } from './api';
import type { ShipmentDetail, ShipmentSummary } from './types';

const rupees = (value: number | null) => (value === null ? '—' : `₹${value.toFixed(2)}`);
const link = (url: string | null, label: string) => (url ? h('a', { href: url, target: '_blank', rel: 'noopener' }, label) : '—');

function renderDetail(s: ShipmentDetail): HTMLElement {
  const a = s.shipping_address;
  return keyValues([
    ['Shipment', `#${s.id}`],
    ['Order', `#${dash(s.order_id)}`],
    ['Status', badge(dash(s.status), (s.status ?? '').startsWith('Cancel') ? 'off' : s.status === 'Delivered' ? 'ok' : 'neutral')],
    ['Courier', dash(s.courier)],
    ['AWB', dash(s.awb)],
    ['Method', dash(s.method)],
    ['Weight / size', `${dash(s.weight)} kg · ${dash(s.dimensions)}`],
    ['Freight cost', rupees(s.cost)],
    ['COD charges', rupees(s.cod_charges)],
    ['Order value', rupees(s.total)],
    ['Deliver to', a ? [a.address, a.address_2, a.city, a.state, a.pincode].filter(Boolean).join(', ') : '—'],
    ['Created', dash(s.created_at)],
    ['Shipped / delivered', `${dash(s.shipped_date)} / ${dash(s.delivered_date)}`],
    ['Label / manifest', h('span', {}, link(s.label_url, 'Label'), ' · ', link(s.manifest_url, 'Manifest'))],
  ]);
}

function showShipment(shipmentId: number): void {
  openModal(`Shipment #${shipmentId}`, () => {
    const area = resultArea();
    area.loading();
    getShipment(shipmentId).then((s) => area.show(renderDetail(s))).catch((error) => area.error(error));
    return area.el;
  });
}

export function renderShipmentsPage(): HTMLElement {
  const list = resultArea();

  const load = async (pageNumber = 1) => {
    list.loading();
    try {
      const data = await listShipments(pageNumber);
      list.show(
        table<ShipmentSummary>(
          [
            { label: 'Shipment', value: (s) => h('strong', {}, `#${dash(s.id)}`) },
            { label: 'Order', value: (s) => `#${dash(s.order_id)}` },
            { label: 'Created', value: (s) => dash(s.created_at) },
            { label: 'Items', value: (s) => s.products.map((p) => `${p.name} × ${p.quantity}`).join(', ') || '—' },
            { label: 'AWB', value: (s) => dash(s.awb) },
            { label: 'Payment', value: (s) => dash(s.payment_method) },
            { label: 'Status', value: (s) => badge(dash(s.status), (s.status ?? '').startsWith('CANCEL') ? 'off' : 'neutral') },
            {
              label: '',
              value: (s) => {
                const view = h('button', { type: 'button', class: 'btn btn-ghost btn-sm' }, 'View');
                view.addEventListener('click', () => s.id && showShipment(s.id));
                return view;
              },
            },
          ],
          data.shipments,
          'No shipments yet. Every order creates one.',
        ),
        pager(data.pagination, (p) => void load(p), 'shipment'),
      );
    } catch (error) {
      list.error(error);
    }
  };
  void load();

  return page('Shipments', 'Each order has a shipment; it gets a courier and AWB when shipped.', card('All shipments', list.el));
}
