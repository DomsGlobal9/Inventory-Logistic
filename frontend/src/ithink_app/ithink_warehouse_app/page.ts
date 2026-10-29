import { h, formValues } from '../../core/dom';
import { alertBox, badge, button, dash, field, iconButton, keyValues, openModal, page, panel, resultArea, searchBox, table, tabs, withBusy } from '../../core/components';
import { pager } from '../../core/pagination';
import { addWarehouse, getWarehouse, listCities, listStates, listWarehouses } from './api';
import type { City, State, Warehouse } from './types';

export const warehouseStatus = (status: string | null) => badge(dash(status), (status ?? '').toLowerCase() === 'approved' ? 'ok' : 'neutral');

let statesCache: Promise<State[]> | null = null;
const states = () => (statesCache ??= listStates().then((d) => d.states));

const options = (items: { id: number; name: string }[], placeholder: string) => [
  h('option', { value: '' }, placeholder),
  ...items.map((i) => h('option', { value: i.id }, i.name)),
];

// State select that refills the city select on change.
function stateCitySelects() {
  const state = h('select', { name: 'state_id', required: true }, h('option', { value: '' }, 'Loading…'));
  const city = h('select', { name: 'city_id', required: true, disabled: true }, h('option', { value: '' }, 'Pick a state first'));
  states()
    .then((list) => state.replaceChildren(...options(list, 'Select state')))
    .catch(() => state.replaceChildren(h('option', { value: '' }, 'Could not load states')));
  state.addEventListener('change', async () => {
    city.disabled = true;
    city.replaceChildren(h('option', { value: '' }, 'Loading…'));
    if (!state.value) return;
    const { cities } = await listCities(Number(state.value));
    city.replaceChildren(...options(cities, 'Select city'));
    city.disabled = false;
  });
  return { state, city };
}

function addWarehouseForm(onAdded: (message: string) => void): HTMLElement {
  const result = resultArea();
  const { state, city } = stateCitySelects();
  const submit = button('Add warehouse', { icon: 'plus', type: 'submit' });
  const form = h(
    'form',
    { class: 'form-grid' },
    field('Company / store name', h('input', { name: 'company_name', required: true, placeholder: 'Scaleezy Boutique' })),
    field('Mobile', h('input', { name: 'mobile', required: true, pattern: '\\d{10}', inputmode: 'numeric', maxlength: 10, placeholder: '9876543210' })),
    field('Address', h('input', { name: 'address1', required: true, minlength: 3, placeholder: 'Shop 12, MG Road' })),
    field('Landmark', h('input', { name: 'address2', placeholder: 'Near City Mall' })),
    field('State', state),
    field('City', city),
    field('PIN code', h('input', { name: 'pincode', required: true, pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, placeholder: '500001' })),
    field('GPS (lat,long)', h('input', { name: 'gps', placeholder: 'Optional' })),
    h('div', { class: 'form-footer actions form-actions' }, submit),
  );
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const v = formValues(form);
    void withBusy(submit, async () => {
      try {
        const added = await addWarehouse({
          company_name: v.company_name,
          address1: v.address1,
          address2: v.address2 || undefined,
          mobile: v.mobile,
          pincode: v.pincode,
          state_id: Number(v.state_id),
          city_id: Number(v.city_id),
          gps: v.gps || undefined,
        });
        onAdded(`${added.message} (ID ${dash(added.warehouse_id)})`);
      } catch (error) {
        result.error(error);
      }
    });
  });
  return h('div', { class: 'stack' }, alertBox('info', 'iThink approves new warehouses before they can be used for orders.'), form, result.el);
}

function findTab(): HTMLElement {
  const result = resultArea();
  const submit = button('Find', { icon: 'search', type: 'submit' });
  const form = h('form', { class: 'form-row' }, field('Warehouse ID', h('input', { name: 'id', required: true, type: 'number', min: 1, placeholder: '94' })), submit);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    void withBusy(submit, async () => {
      try {
        const w = await getWarehouse(Number(formValues(form).id));
        result.show(
          keyValues([
            ['Name', h('strong', {}, dash(w.company_name))],
            ['Status', warehouseStatus(w.status)],
            ['Mobile', dash(w.mobile)],
            ['PIN code', dash(w.pincode)],
            ['Address', [w.address1, w.address2].filter(Boolean).join(', ') || '—'],
            ['City / state', `${dash(w.city)}, ${dash(w.state)}`],
          ]),
        );
      } catch (error) {
        result.error(error);
      }
    });
  });
  return h('div', { class: 'stack' }, form, result.el);
}

function citiesTab(): HTMLElement {
  const result = resultArea();
  const count = badge('—');
  const select = h('select', {}, h('option', { value: '' }, 'Loading…'));
  states()
    .then((list) => select.replaceChildren(...options(list, 'Select state')))
    .catch((error) => result.error(error));
  select.addEventListener('change', async () => {
    if (!select.value) return;
    result.loading();
    try {
      const data = await listCities(Number(select.value));
      count.textContent = `${data.total} cities`;
      result.show(table<City>([{ label: 'City', value: (c) => c.name }, { label: 'City ID', value: (c) => c.id, align: 'right' }], data.cities));
    } catch (error) {
      result.error(error);
    }
  });
  return h('div', { class: 'stack' }, h('div', { class: 'form-row' }, field('State', select), count), result.el);
}

function listTab(count: HTMLElement): { el: HTMLElement; reload: () => Promise<void> } {
  const list = resultArea();
  let search = '';
  let currentPage = 1;

  const load = async (pageNumber = currentPage) => {
    currentPage = pageNumber;
    list.loading();
    try {
      const data = await listWarehouses(pageNumber, 10, search || undefined);
      if (!search) count.textContent = String(data.pagination.total);
      list.show(
        table<Warehouse>(
          [
            { label: 'Warehouse ID', value: (w) => h('strong', {}, dash(w.id)) },
            { label: 'Name', value: (w) => h('div', {}, dash(w.company_name), h('div', { class: 'muted' }, dash(w.mobile))) },
            { label: 'Address', value: (w) => [w.address1, w.address2].filter(Boolean).join(', ') || '—', wrap: true },
            { label: 'City / state', value: (w) => `${dash(w.city)}, ${dash(w.state)}` },
            { label: 'PIN', value: (w) => dash(w.pincode) },
            { label: 'Status', value: (w) => warehouseStatus(w.status) },
          ],
          data.warehouses,
          search ? `No warehouse matches “${search}”` : 'No warehouses yet',
        ),
        pager(data.pagination, (p) => void load(p), 'warehouse'),
      );
    } catch (error) {
      list.error(error);
    }
  };

  const searchForm = searchBox('Search name, PIN, city or ID', (text) => {
    search = text;
    return load(1);
  });
  const refresh = iconButton('refresh', 'Refresh', { onClick: (b) => withBusy(b, () => load()) });
  void load();
  return { el: h('div', { class: 'stack' }, h('div', { class: 'toolbar' }, searchForm, refresh), list.el), reload: () => load(1) };
}

export function renderIThinkWarehousePage(): HTMLElement {
  const notice = resultArea();
  const count = badge('…');
  const list = listTab(count);
  const addButton = button('Add warehouse', {
    icon: 'plus',
    onClick: () =>
      openModal('Add warehouse', (close) =>
        addWarehouseForm((message) => {
          close();
          notice.show(alertBox('success', message));
          void list.reload();
        }),
      ),
  });
  return page(
    'Warehouses',
    panel('iThink warehouses', [count, addButton], notice.el, tabs([
      { label: 'All warehouses', render: () => list.el },
      { label: 'Find by ID', render: findTab },
      { label: 'States & cities', render: citiesTab },
    ])),
  );
}
