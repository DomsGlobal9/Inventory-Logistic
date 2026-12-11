import { ask } from '../../core/ui';
import { h, formValues } from '../../core/dom';
import { alertBox, badge, button, dash, field, iconButton, openModal, page, panel, resultArea, table, withBusy } from '../../core/components';
import { addPickupLocation, listPickupLocations } from './api';
import type { AddPickupLocationRequest, PickupLocation } from './types';

function renderList(locations: PickupLocation[]): HTMLElement {
  return table<PickupLocation>(
    [
      { label: 'Name', value: (l) => h('div', {}, h('strong', {}, dash(l.pickup_location)), l.is_primary_location ? h('div', { class: 'tags' }, badge('Primary', 'ok')) : null) },
      { label: 'Contact', value: (l) => h('div', {}, dash(l.name), h('div', { class: 'muted' }, dash(l.phone))) },
      { label: 'Address', value: (l) => [l.address, l.address_2, l.city, l.state].filter(Boolean).join(', '), wrap: true },
      { label: 'PIN', value: (l) => dash(l.pin_code) },
      { label: 'Phone', value: (l) => (l.phone_verified ? badge('Verified', 'ok') : badge('Unverified', 'off')) },
    ],
    locations,
    'No pickup locations yet',
  );
}

const input = (name: string, attrs: Record<string, string | number | boolean> = {}) =>
  h('input', { name, required: true, ...attrs });

function renderAddForm(onAdded: (message: string) => void): HTMLElement {
  const result = resultArea();
  const submit = button('Add location', { icon: 'plus', type: 'submit' });

  const form = h(
    'form',
    { class: 'form-grid' },
    field('Location name', input('pickup_location', { maxlength: 36, placeholder: 'Boutique Main Store' })),
    field('Contact name', input('name', { placeholder: 'Priya Sharma' })),
    field('Email', input('email', { type: 'email', placeholder: 'store@example.com' })),
    field('Phone', input('phone', { pattern: '\\d{10}', inputmode: 'numeric', maxlength: 10, placeholder: '9876543210' })),
    field('Address line 1', input('address', { maxlength: 80, placeholder: 'Shop 12, MG Road' })),
    field('Address line 2', h('input', { name: 'address_2', placeholder: 'Near City Mall' })),
    field('City', input('city', { placeholder: 'Bengaluru' })),
    field('State', input('state', { placeholder: 'Karnataka' })),
    field('Country', input('country', { value: 'India' })),
    field('PIN code', input('pin_code', { pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, placeholder: '560001' })),
    h('div', { class: 'form-footer actions form-actions' }, submit),
  );

  form.addEventListener('submit', async (event) => {
    event.preventDefault();
    if (!await ask('This creates a permanent pickup address in your Shiprocket account (it cannot be deleted via API). Continue?')) return;
    const { address_2, ...values } = formValues(form);
    const body = { ...values, ...(address_2 ? { address_2 } : {}) } as unknown as AddPickupLocationRequest;

    void withBusy(submit, async () => {
      try {
        const added = await addPickupLocation(body);
        onAdded(`${added.message} (ID ${dash(added.pickup_id)})`);
      } catch (error) {
        result.error(error);
      }
    });
  });

  return h('div', { class: 'stack' }, alertBox('warning', 'Permanent in Shiprocket (cannot be deleted). Use real boutique details.'), form, result.el);
}

export function renderPickupPage(): HTMLElement {
  const notice = resultArea();
  const list = resultArea();
  const count = badge('…');

  const load = async () => {
    list.loading();
    try {
      const data = await listPickupLocations();
      count.textContent = String(data.total);
      list.show(renderList(data.pickup_locations));
    } catch (error) {
      count.textContent = '—';
      list.error(error);
    }
  };

  const refreshButton = iconButton('refresh', 'Refresh', { onClick: (b) => withBusy(b, load) });
  const addButton = button('Add location', {
    icon: 'plus',
    onClick: () =>
      openModal('Add pickup location', (close) =>
        renderAddForm((message) => {
          close();
          notice.show(alertBox('success', message));
          void load();
        }),
      ),
  });

  void load();

  return page('Pickup locations', panel('Locations', [count, refreshButton, addButton], notice.el, list.el));
}
