import { formValues, h } from '../core/dom';
import {
  alertBox, badge, button, dash, editButton, field, formatDate, iconButton, openModal, page, panel, resultArea, table, withBusy,
} from '../core/components';
import { listPickupLocations } from '../shiprocket_app/shiprocket_pickup_app/api';
import { listWarehouses } from '../ithink_app/ithink_warehouse_app/api';
import { listPickups, mapPickup } from './api';
import { shopInput } from './shared';
import type { PickupMapping, PickupMappingRequest } from './types';

// The partner's own list as a dropdown, or a plain input when it cannot be loaded (no credentials, offline).
async function partnerPicker(kind: 'shiprocket' | 'ithink', current: string | number | null): Promise<HTMLElement> {
  const name = kind === 'shiprocket' ? 'shiprocket_location' : 'ithink_warehouse_id';
  try {
    const options =
      kind === 'shiprocket'
        ? (await listPickupLocations()).pickup_locations
            .filter((l) => l.pickup_location)
            .map((l) => ({ value: l.pickup_location!, text: `${l.pickup_location} · ${[l.city, l.pin_code].filter(Boolean).join(' ')}` }))
        : (await listWarehouses(1, 100)).warehouses
            .filter((w) => w.id)
            .map((w) => ({ value: String(w.id), text: `${w.id} · ${[w.company_name, w.city, w.pincode].filter(Boolean).join(', ')}${w.status ? ` (${w.status})` : ''}` }));
    const known = current === null || options.some((o) => o.value === String(current));
    return h(
      'select',
      { name },
      h('option', { value: '' }, '— not used —'),
      ...options.map((o) => h('option', { value: o.value, selected: o.value === String(current) }, o.text)),
      known ? null : h('option', { value: String(current), selected: true }, `${current} (not in the partner's list)`),
    );
  } catch {
    return h('input', {
      name,
      value: current ?? '',
      placeholder: kind === 'shiprocket' ? 'Pickup location name' : 'Warehouse ID',
      inputmode: kind === 'ithink' ? 'numeric' : null,
      title: "Couldn't load the partner's list; type it instead",
    });
  }
}

function mappingForm(clientId: string, existing: PickupMapping | null, onSaved: (m: PickupMapping) => void): HTMLElement {
  const result = resultArea();
  const submit = button('Save', { type: 'submit' });
  const pickers = h('div', { class: 'form-grid' }, h('p', { class: 'muted' }, 'Loading your Shiprocket pickup locations and iThink warehouses…'));
  const form = h(
    'form',
    { class: 'stack' },
    h(
      'div',
      { class: 'form-grid' },
      field('Store ID', h('input', { name: 'location_id', required: true, value: existing?.location_id ?? '', readonly: !!existing, placeholder: '84ab…' }),
        "Inventory's pickup.location_id (shown on a parcel that needs attention)"),
      field('Store name', h('input', { name: 'name', value: existing?.name ?? '', placeholder: 'Main Store' })),
      field('Store PIN code', h('input', { name: 'postcode', required: true, pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, value: existing?.postcode ?? '', placeholder: '500001' }), 'Used to compare courier rates'),
    ),
    pickers,
    h('div', { class: 'form-footer actions form-actions' }, h('span', { class: 'muted' }, 'Give at least one partner. The cheapest courier is chosen from the partners given.'), submit),
    result.el,
  );

  void Promise.all([partnerPicker('shiprocket', existing?.shiprocket_location ?? null), partnerPicker('ithink', existing?.ithink_warehouse_id ?? null)]).then(([sr, it]) =>
    pickers.replaceChildren(field('Shiprocket pickup location', sr), field('iThink warehouse', it)),
  );

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const v = formValues(form);
    if (!v.shiprocket_location && !v.ithink_warehouse_id) {
      result.show(alertBox('error', 'Choose a Shiprocket pickup location, an iThink warehouse, or both.'));
      return;
    }
    const body: PickupMappingRequest = { postcode: v.postcode };
    if (v.name) body.name = v.name;
    if (v.shiprocket_location) body.shiprocket_location = v.shiprocket_location;
    if (v.ithink_warehouse_id) body.ithink_warehouse_id = Number(v.ithink_warehouse_id);
    void withBusy(submit, async () => {
      try {
        onSaved(await mapPickup(clientId, v.location_id, body));
      } catch (error) {
        result.error(error);
      }
    });
  });
  return form;
}

function renderMappings(rows: PickupMapping[], onEdit: (m: PickupMapping) => void): HTMLElement {
  return table<PickupMapping>(
    [
      { label: 'Store', value: (m) => h('div', {}, h('strong', {}, dash(m.name)), h('div', { class: 'muted' }, m.location_id)) },
      { label: 'PIN', value: (m) => m.postcode },
      { label: 'Shiprocket', value: (m) => (m.shiprocket_location ? m.shiprocket_location : badge('Not used')) },
      { label: 'iThink warehouse', value: (m) => (m.ithink_warehouse_id ? String(m.ithink_warehouse_id) : badge('Not used')) },
      { label: 'Updated', value: (m) => formatDate(m.updated_at) },
      { label: '', value: (m) => editButton(() => onEdit(m)) },
    ],
    rows,
    "No stores mapped for this shop yet. Its parcels can't be booked until their store is mapped.",
  );
}

export function renderStoresPage(): HTMLElement {
  const notice = resultArea();
  const list = resultArea();
  const count = badge('—');
  const shop = shopInput({ required: true, 'aria-label': 'Shop' });

  const clientId = () => shop.input.value.trim();

  const load = async () => {
    if (!clientId()) {
      count.textContent = '—';
      list.show(h('p', { class: 'empty' }, 'Choose a shop to see its stores.'));
      return;
    }
    list.loading();
    try {
      const rows = await listPickups(clientId());
      count.textContent = String(rows.length);
      list.show(renderMappings(rows, (m) => openForm(m)));
    } catch (error) {
      list.error(error);
    }
  };

  const openForm = (existing: PickupMapping | null) => {
    if (!clientId()) {
      notice.show(alertBox('error', 'Choose a shop first.'));
      return;
    }
    const shopId = clientId();
    openModal(existing ? `Store ${existing.name ?? existing.location_id}` : `Map a store of ${shopId}`, (close) =>
      mappingForm(shopId, existing, (saved) => {
        close();
        notice.show(alertBox('success', `Saved. Parcels from ${saved.name ?? saved.location_id} can now be booked.`));
        void load();
      }),
    'md');
  };

  const showForm = h('form', { class: 'form-row' }, field('Shop', shop.el), button('Show stores', { type: 'submit', variant: 'secondary' }));
  showForm.addEventListener('submit', (event) => {
    event.preventDefault();
    notice.show();
    void load();
  });
  // Open the first known shop straight away.
  void shop.shops.then((rows) => {
    if (!clientId() && rows.length) {
      shop.input.value = rows[0].client_id;
      void load();
    }
  });
  void load();

  return page(
    'Store mapping',
    panel(
      'Stores',
      [count, iconButton('refresh', 'Refresh', { onClick: (b) => withBusy(b, load) }), button('Map a store', { icon: 'plus', onClick: () => openForm(null) })],
      h('p', { class: 'muted' }, "Each shop store a parcel ships from must be linked to the partner's pickup address: a Shiprocket pickup location, an iThink warehouse, or both."),
      showForm,
      notice.el,
      list.el,
    ),
  );
}
