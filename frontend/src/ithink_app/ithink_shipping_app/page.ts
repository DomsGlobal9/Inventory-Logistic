import { ask } from '../../core/ui';
import { h, formValues } from '../../core/dom';
import { alertBox, button, field, page, resultArea, withBusy, tabs } from '../../core/components';
import { trackShipments } from '../ithink_orders_app/api';
import { renderTracking } from '../ithink_orders_app/tracking';
import { splitList } from '../ithink_types';
import { addNdrActions, getDocument } from './api';
import type { DocumentType, NdrAction } from './types';

const awbInput = (placeholder: string) => h('input', { name: 'awbs', required: true, placeholder, autocomplete: 'off' });

function trackTab(): HTMLElement {
  const result = resultArea();
  const submit = button('Track', { icon: 'route', type: 'submit' });
  const form = h('form', { class: 'form-row' }, field('AWB numbers (max 10)', awbInput('1369010531020, 1369010531021')), submit);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const awbs = splitList(formValues(form).awbs);
    void withBusy(submit, async () => {
      try {
        const data = await trackShipments(awbs);
        result.show(...(data.shipments.length ? data.shipments.map(renderTracking) : [alertBox('warning', 'No tracking data')]));
      } catch (error) {
        result.error(error);
      }
    });
  });
  return h('div', { class: 'stack' }, form, result.el);
}

function documentsTab(): HTMLElement {
  const result = resultArea();
  const submit = button('Get PDF', { icon: 'fileText', type: 'submit' });
  const pageSize = h('select', { name: 'page_size' }, ...['A4', 'A5', 'A6'].map((s) => h('option', { value: s }, s)));
  const docType = h('select', { name: 'document' }, h('option', { value: 'label' }, 'Shipping label'), h('option', { value: 'manifest' }, 'Manifest'), h('option', { value: 'invoice' }, 'Invoice'));
  const sizeField = field('Label size', pageSize);
  docType.addEventListener('change', () => (sizeField.hidden = docType.value !== 'label'));
  const form = h('form', { class: 'form-row' }, field('Document', docType), field('AWB numbers (max 100)', awbInput('1369010531020')), sizeField, submit);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const v = formValues(form);
    const document = v.document as DocumentType;
    void withBusy(submit, async () => {
      try {
        const doc = await getDocument(document, splitList(v.awbs), document === 'label' ? { page_size: v.page_size } : {});
        result.show(
          h('div', { class: 'alert alert-success' }, `${doc.awb_count} AWB(s): `, h('a', { href: doc.file_url, target: '_blank', rel: 'noopener' }, `Open ${document} PDF`)),
        );
      } catch (error) {
        result.error(error);
      }
    });
  });
  return h('div', { class: 'stack' }, form, result.el);
}

function ndrTab(): HTMLElement {
  const result = resultArea();
  const submit = button('Send', { icon: 'route', type: 'submit' });
  const action = h('select', { name: 'action' }, h('option', { value: 'reattempt' }, 'Reattempt delivery'), h('option', { value: 'rto' }, 'Return to origin (RTO)'));
  const reattempt = h(
    'div',
    { class: 'form-grid' },
    field('Reattempt date', h('input', { name: 'reattempt_date', type: 'date' })),
    field('Time', h('input', { name: 'reattempt_time', type: 'text', placeholder: '14:30', pattern: '[0-2]?[0-9]:[0-5][0-9]' })),
    field('Customer mobile', h('input', { name: 'mobile', pattern: '\\d{10}', inputmode: 'numeric', maxlength: 10, placeholder: 'Optional' })),
    field('Address type', h('select', { name: 'address_type' }, h('option', { value: '' }, '—'), h('option', { value: 'home' }, 'Home'), h('option', { value: 'office' }, 'Office'))),
    field('Corrected address', h('input', { name: 'address', placeholder: 'Optional' })),
  );
  const rto = h('div', { class: 'form-grid', hidden: true }, field('RTO reason', h('input', { name: 'rto_remark', placeholder: 'Customer refused the parcel' })));
  const sync = () => {
    const isRto = action.value === 'rto';
    reattempt.hidden = isRto;
    rto.hidden = !isRto;
    (reattempt.querySelector('[name=reattempt_date]') as HTMLInputElement).required = !isRto;
    (rto.querySelector('[name=rto_remark]') as HTMLInputElement).required = isRto;
  };
  action.addEventListener('change', sync);
  const form = h(
    'form',
    { class: 'stack' },
    h('div', { class: 'form-grid' }, field('AWB number', h('input', { name: 'awb_number', required: true, placeholder: 'SDD1001008' })), field('Action', action)),
    reattempt,
    rto,
    h('div', { class: 'actions form-actions' }, submit),
    result.el,
  );
  sync();
  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    const v = formValues(form);
    const body: NdrAction =
      v.action === 'rto'
        ? { awb_number: v.awb_number, action: 'rto', rto_remark: v.rto_remark }
        : {
            awb_number: v.awb_number, action: 'reattempt', reattempt_date: v.reattempt_date,
            reattempt_time: v.reattempt_time ? `${v.reattempt_time}:00` : undefined, mobile: v.mobile || undefined,
            address: v.address || undefined, address_type: (v.address_type || undefined) as NdrAction['address_type'],
          };
    if (body.action === 'rto' && !await ask(`Return ${body.awb_number} to origin? RTO freight is charged.`)) return;
    void withBusy(submit, async () => {
      try {
        const r = await addNdrActions([body]);
        result.show(alertBox(r.success ? 'success' : 'warning', [r.message, ...r.results.map((x) => `${x.key}: ${x.remark ?? (x.success ? 'ok' : 'failed')}`)].join(' · ')));
      } catch (error) {
        result.error(error);
      }
    });
  });
  return form;
}

export function renderIThinkShippingPage(): HTMLElement {
  return page(
    'Tracking & labels',
    h('section', { class: 'card' }, tabs([
      { label: 'Track', render: trackTab },
      { label: 'Labels & documents', render: documentsTab },
      { label: 'Failed delivery (NDR)', render: ndrTab },
    ])),
  );
}
