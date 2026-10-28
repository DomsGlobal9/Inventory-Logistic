import { h, formValues } from '../../core/dom';
import { alertBox, badge, card, dash, field, page, resultArea, table, withBusy } from '../../core/components';
import { addPickupLocation, listPickupLocations } from './api';
import type { AddPickupLocationRequest, PickupLocation } from './types';

function renderList(locations: PickupLocation[]): HTMLElement {
  return table<PickupLocation>(
    [
      { label: 'Name', value: (l) => h('strong', {}, dash(l.pickup_location)) },
      { label: 'Contact', value: (l) => `${dash(l.name)} · ${dash(l.phone)}` },
      { label: 'Address', value: (l) => [l.address, l.address_2, l.city, l.state].filter(Boolean).join(', ') },
      { label: 'PIN', value: (l) => dash(l.pin_code) },
      { label: 'Phone', value: (l) => (l.phone_verified ? badge('Verified', 'ok') : badge('Unverified', 'off')) },
      { label: 'Primary', value: (l) => (l.is_primary_location ? 'Yes' : '') },
    ],
    locations,
    'No pickup locations yet',
  );
}

const input = (name: string, attrs: Record<string, string | number | boolean> = {}) =>
  h('input', { name, required: true, ...attrs });

function renderAddForm(onAdded: () => void): HTMLElement {
  const result = resultArea();
  const submit = h('button', { type: 'submit', class: 'btn' }, 'Add pickup location');

  const form = h(
    'form',
    { class: 'form-grid' },
    field('Location name', input('pickup_location', { maxlength: 36, placeholder: 'Boutique Main Store' }), 'Unique, max 36 characters'),
    field('Contact name', input('name', { placeholder: 'Priya Sharma' })),
    field('Email', input('email', { type: 'email', placeholder: 'store@example.com' })),
    field('Phone', input('phone', { pattern: '\\d{10}', inputmode: 'numeric', maxlength: 10, placeholder: '9876543210' })),
    field('Address line 1', input('address', { maxlength: 80, placeholder: 'Shop 12, MG Road' }), 'Include shop / house / road number'),
    field('Address line 2', h('input', { name: 'address_2', placeholder: 'Near City Mall' })),
    field('City', input('city', { placeholder: 'Bengaluru' })),
    field('State', input('state', { placeholder: 'Karnataka' })),
    field('Country', input('country', { value: 'India' })),
    field('PIN code', input('pin_code', { pattern: '\\d{6}', inputmode: 'numeric', maxlength: 6, placeholder: '560001' })),
    h('div', { class: 'form-footer' }, submit),
  );

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    if (!confirm('This creates a permanent pickup address in your Shiprocket account (it cannot be deleted via API). Continue?')) return;
    const { address_2, ...values } = formValues(form);
    const body = { ...values, ...(address_2 ? { address_2 } : {}) } as unknown as AddPickupLocationRequest;

    void withBusy(submit, async () => {
      result.loading('Adding…');
      try {
        const added = await addPickupLocation(body);
        result.show(alertBox('success', `${added.message} (ID ${dash(added.pickup_id)})`));
        form.reset();
        onAdded();
      } catch (error) {
        result.error(error);
      }
    });
  });

  return h('div', { class: 'stack' }, alertBox('warning', 'Adding a location is permanent in Shiprocket. Use real boutique details.'), form, result.el);
}

export function renderPickupPage(): HTMLElement {
  const list = resultArea();
  const summary = h('p', { class: 'muted' });
  const refreshButton = h('button', { type: 'button', class: 'btn btn-ghost' }, 'Refresh');

  const load = async () => {
    list.loading();
    try {
      const data = await listPickupLocations();
      summary.textContent = `${data.total} location(s)${data.company_name ? ` · ${data.company_name}` : ''}`;
      list.show(renderList(data.pickup_locations));
    } catch (error) {
      summary.textContent = '';
      list.error(error);
    }
  };

  refreshButton.addEventListener('click', () => withBusy(refreshButton, load));
  void load();

  return page(
    'Pickup locations',
    'Boutique stores and warehouses that couriers pick parcels up from.',
    card('Registered locations', h('div', { class: 'actions' }, summary, refreshButton), list.el),
    card('Add a location', renderAddForm(() => void load())),
  );
}
