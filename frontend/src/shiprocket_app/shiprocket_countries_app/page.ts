import { h, formValues } from '../../core/dom';
import { card, dash, field, keyValues, page, resultArea, table, withBusy } from '../../core/components';
import { getPostcode, listCountries, listZones } from './api';
import type { Zone } from './types';

const INDIA_ID = 99;

function postcodeCard(): HTMLElement {
  const result = resultArea();
  const submit = h('button', { type: 'submit', class: 'btn' }, 'Look up');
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
  return card("PIN code lookup (Shiprocket's data)", form, result.el);
}

function zonesCard(): HTMLElement {
  const select = h('select', { name: 'country' }, h('option', {}, 'Loading countries…'));
  const result = resultArea();

  const loadZones = async (countryId: number) => {
    result.loading();
    try {
      const data = await listZones(countryId);
      result.show(
        h('p', { class: 'muted' }, `${data.total} state(s) / zone(s)`),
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
      select.replaceChildren(
        ...data.countries.map((c) => h('option', { value: c.id ?? '' }, `${c.name} (${c.iso_code_2}, ${c.isd_code})`)),
      );
      select.value = String(INDIA_ID);
      void loadZones(INDIA_ID);
    })
    .catch((error) => result.error(error));
  select.addEventListener('change', () => void loadZones(Number(select.value)));

  return card('Countries & states', h('div', { class: 'form-row' }, field('Country', select)), result.el);
}

export function renderCountriesPage(): HTMLElement {
  return page(
    'Countries & PIN codes',
    'Location data from Shiprocket: country codes, states and PIN code localities (read-only).',
    postcodeCard(),
    zonesCard(),
  );
}
