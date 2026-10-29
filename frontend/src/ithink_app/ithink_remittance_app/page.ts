import { h } from '../../core/dom';
import { alertBox, dash, page, panel, resultArea, rupees, table, tabs } from '../../core/components';
import { daysAgo } from '../ithink_types';
import { getRemittanceDetails, listRemittances } from './api';
import type { Remittance, RemittanceShipment } from './types';

export function renderIThinkRemittancePage(): HTMLElement {
  const summary = resultArea();
  const shipments = resultArea();
  const date = h('input', { type: 'date', value: daysAgo(1), 'aria-label': 'Remittance date' });

  const load = async () => {
    summary.loading();
    shipments.loading();
    listRemittances(date.value)
      .then((d) =>
        summary.show(
          d.total
            ? table<Remittance>(
                [
                  { label: 'Date', value: (r) => dash(r.remittance_date) },
                  { label: 'COD collected', value: (r) => rupees(r.cod_generated), align: 'right' },
                  { label: 'Bills adjusted', value: (r) => rupees(r.bill_adjusted), align: 'right' },
                  { label: 'Refunds', value: (r) => rupees(r.refund_adjusted), align: 'right' },
                  { label: 'Charges + GST', value: (r) => rupees((r.transaction_charges ?? 0) + (r.transaction_gst_charges ?? 0)), align: 'right' },
                  { label: 'To wallet', value: (r) => rupees(r.wallet_amount), align: 'right' },
                  { label: 'Paid to bank', value: (r) => h('strong', {}, rupees(r.cod_remitted)), align: 'right' },
                ],
                d.remittances,
              )
            : alertBox('info', d.message ?? 'No remittance on this date'),
        ),
      )
      .catch((error) => summary.error(error));
    getRemittanceDetails(date.value)
      .then((d) =>
        shipments.show(
          d.total
            ? table<RemittanceShipment>(
                [
                  { label: 'AWB', value: (s) => h('strong', {}, dash(s.awb)) },
                  { label: 'Order', value: (s) => dash(s.order_no) },
                  { label: 'Delivered', value: (s) => dash(s.delivered_date) },
                  { label: 'Amount', value: (s) => rupees(s.amount), align: 'right' },
                ],
                d.shipments,
              )
            : alertBox('info', d.message ?? 'No shipments in this remittance'),
          d.total ? h('p', { class: 'muted' }, `${d.total} shipment(s) · total ${rupees(d.total_amount)}`) : null,
        ),
      )
      .catch((error) => shipments.error(error));
  };
  date.addEventListener('change', () => void load());
  void load();

  return page(
    'COD remittance',
    panel('Remittance', [date], tabs([
      { label: 'Summary', render: () => summary.el },
      { label: 'Shipments', render: () => shipments.el },
    ])),
  );
}
