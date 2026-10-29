import { h } from '../../core/dom';
import { alertBox, badge, dash, keyValues, openModal, resultArea, table } from '../../core/components';
import { trackShipments } from './api';
import type { Tracking, TrackingScan } from './types';

// iThink status codes: DL delivered, CN cancelled, RT returning, UD in progress.
export const trackingBadge = (status: string | null, code: string | null) =>
  badge(dash(status), code === 'DL' ? 'ok' : code === 'CN' || code === 'RT' ? 'off' : 'neutral');

export function renderTracking(t: Tracking): HTMLElement {
  if (!t.found) return alertBox('warning', `${t.awb}: ${t.message ?? 'Not found'}`);
  return h(
    'div',
    { class: 'stack' },
    keyValues([
      ['AWB', h('strong', {}, t.awb)],
      ['Status', trackingBadge(t.current_status, t.current_status_code)],
      ['Courier', dash(t.courier)],
      ['Order', dash(t.order_number)],
      ['Customer', `${dash(t.customer_name)} · ${dash(t.customer_city)} ${t.customer_pincode ?? ''}`],
      ['Expected delivery', dash(t.expected_delivery_date)],
      ['Picked up / delivered', `${dash(t.pickup_date)} / ${dash(t.delivery_date)}`],
      ['Delivery attempts', dash(t.out_for_delivery_count)],
    ]),
    table<TrackingScan>(
      [
        { label: 'When', value: (s) => dash(s.date_time) },
        { label: 'Status', value: (s) => dash(s.status) },
        { label: 'Location', value: (s) => dash(s.location) },
        { label: 'Remark', value: (s) => [s.remark, s.reason].filter(Boolean).join(' · ') || '—', wrap: true },
      ],
      t.scans,
      'No scans yet',
    ),
  );
}

export function showTracking(awb: string): void {
  openModal(`Tracking ${awb}`, () => {
    const area = resultArea();
    area.loading();
    trackShipments([awb])
      .then((data) => area.show(...(data.shipments.length ? data.shipments.map(renderTracking) : [alertBox('warning', 'No tracking data')])))
      .catch((error) => area.error(error));
    return area.el;
  });
}
