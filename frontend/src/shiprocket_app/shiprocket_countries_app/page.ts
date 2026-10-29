import { h, formValues } from '../../core/dom';
import { badge, button, dash, field, keyValues, page, resultArea, table, tabs, withBusy } from '../../core/components';
import { getPostcode, listCountries, listZones } from './api';
import type { Zone } from './types';

const INDIA_ID = 99;

function postcodeTab(): HTMLElement {
  const result = resultArea();
  const submit = button('Look up', { icon: 'search', type: 'submit' });
  const form = h(
    'form',
    { class: 'form-row' },
    field('PIN code', h('input', { name: 'postcode', required: true, pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, placeholder: '560038' })),
    submit,
  );
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const { postcode } = formValues(form);
    void withBusy(submit, async () => {
      result.loading();
      try {
        const p = await getPostcode(postcode);
        result.show(
          keyValues([
            ['PIN code', p.postcode],
            ['City', dash(p.city)],
            ['State', `${dash(p.state)} (${dash(p.state_code)})`],
            ['Country', dash(p.country)],
            ['Localities', p.localities.join(', ') || '—'],
            ['Coordinates', p.latitude && p.longitude ? `${p.latitude}, ${p.longitude}` : '—'],
          ]),
        );
      } catch (error) {
        result.error(error);
      }
    });
  });
  return h('div', { class: 'stack' }, form, result.el);
}

function zonesTab(): HTMLElement {
  const select = h('select', { name: 'country' }, h('option', {}, 'Loading countries…'));
  const count = badge('…');
  const result = resultArea();

  const loadZones = async (countryId: number) => {
    result.loading();
    try {
      const data = await listZones(countryId);
      count.textContent = `${data.total} states`;
      result.show(
        table<Zone>(
          [
            { label: 'Name', value: (z) => dash(z.name) },
            { label: 'Code', value: (z) => dash(z.code) },
            { label: 'State code', value: (z) => dash(z.state_code) },
          ],
          data.zones,
        ),
      );
    } catch (error) {
      result.error(error);
    }
  };

  listCountries()
    .then((data) => {
      select.replaceChildren(...data.countries.map((c) => h('option', { value: c.id ?? '' }, `${c.name} (${c.iso_code_2}, ${c.isd_code})`)));
      select.value = String(INDIA_ID);
      void loadZones(INDIA_ID);
    })
    .catch((error) => result.error(error));
  select.addEventListener('change', () => void loadZones(Number(select.value)));

  return h('div', { class: 'stack' }, h('div', { class: 'form-row' }, field('Country', select), count), result.el);
}

export function renderCountriesPage(): HTMLElement {
  return page(
    'Countries & PIN codes',
    h('section', { class: 'card' }, tabs([
      { label: 'PIN lookup', render: postcodeTab },
      { label: 'Countries & states', render: zonesTab },
    ])),
  );
}
