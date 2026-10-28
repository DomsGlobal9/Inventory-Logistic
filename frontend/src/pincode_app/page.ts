import { h, formValues } from '../core/dom';
import { card, dash, field, keyValues, page, resultArea, table, withBusy } from '../core/components';
import { getPincodeDetails } from './api';
import type { PincodeDetails, PincodeSource, PostOffice } from './types';

function renderDetails(data: PincodeDetails): HTMLElement {
  return h(
    'div',
    { class: 'stack' },
    keyValues([
      ['PIN code', data.pincode],
      ['State', dash(data.state)],
      ['District', dash(data.district)],
      ['Block', dash(data.block)],
      ['Other districts', dash(data.districts?.join(', '))],
      ['Source', data.source],
    ]),
    data.message ? h('p', { class: 'muted' }, data.message) : null,
    table<PostOffice>(
      [
        { label: 'Post office', value: (o) => o.name },
        { label: 'Type', value: (o) => dash(o.branch_type) },
        { label: 'Delivery', value: (o) => dash(o.delivery_status) },
        { label: 'District', value: (o) => dash(o.district) },
        { label: 'Division', value: (o) => dash(o.division) },
      ],
      data.post_offices ?? [],
      'No post office branches in this source',
    ),
  );
}

export function renderPincodePage(): HTMLElement {
  const result = resultArea();
  const submit = h('button', { type: 'submit', class: 'btn' }, 'Look up');

  const form = h(
    'form',
    { class: 'form-row' },
    field('PIN code', h('input', { name: 'pincode', required: true, pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, placeholder: '560001' })),
    field(
      'Source',
      h('select', { name: 'source' },
        h('option', { value: 'internal' }, 'Internal dataset (fast)'),
        h('option', { value: 'external' }, 'India Post API (live)'),
      ),
    ),
    submit,
  );

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const { pincode, source } = formValues(form);
    void withBusy(submit, async () => {
      result.loading();
      try {
        result.show(renderDetails(await getPincodeDetails(pincode, source as PincodeSource)));
      } catch (error) {
        result.error(error);
      }
    });
  });

  return page('Pincode lookup', 'State, district and post offices for an Indian PIN code.', card('Search', form, result.el));
}
