import { ask } from '../core/ui';
import { formValues, h } from '../core/dom';
import {
  alertBox, badge, button, card, dash, field, formatDate, iconButton, keyValues, openModal, page, panel, resultArea,
  rupees, table, tabs, withBusy,
} from '../core/components';
import { getProduct, getProducts, listAllProducts, listShops, searchProducts, switchShopOff, switchShopOn } from './api';
import { externalLink, shopInput } from './shared';
import type { Product, ProductHit, Shop } from './types';

// ---------- Shops ----------

function switchOnForm(onDone: (shop: Shop) => void): HTMLElement {
  const result = resultArea();
  const submit = button('Switch on', { type: 'submit' });
  const form = h(
    'form',
    { class: 'stack' },
    alertBox('warning', 'From now on this shop packs its orders in Inventory and every parcel comes here to be booked. The addresses of its stores arrive by themselves.'),
    h(
      'div',
      { class: 'form-grid' },
      field('Shop (clientId)', h('input', { name: 'client_id', required: true, maxlength: 100, placeholder: "Inventory's clientId" })),
      field('Name', h('input', { name: 'name', maxlength: 200, placeholder: 'Lakshmi Silks' }), 'For people; optional'),
    ),
    h('div', { class: 'form-footer actions form-actions' }, submit),
    result.el,
  );
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const { client_id, name } = formValues(form);
    void withBusy(submit, async () => {
      try {
        onDone(await switchShopOn(client_id, name || undefined));
      } catch (error) {
        result.error(error);
      }
    });
  });
  return form;
}

function shopsPanel(): HTMLElement {
  const notice = resultArea();
  const list = resultArea();
  const count = badge('…');

  const load = async () => {
    list.loading();
    try {
      const shops = await listShops();
      count.textContent = String(shops.length);
      list.show(
        table<Shop>(
          [
            { label: 'Shop', value: (s) => h('div', {}, h('strong', {}, dash(s.name)), h('div', { class: 'muted' }, s.client_id)) },
            { label: 'Logistics', value: (s) => (s.enabled ? badge('On', 'ok') : badge('Off', 'off')) },
            { label: 'Since', value: (s) => formatDate(s.enabled ? s.enabled_at : s.disabled_at) },
            {
              label: '',
              value: (s) =>
                s.enabled
                  ? button('Switch off', { small: true, variant: 'danger', onClick: (b) => toggle(s, false, b) })
                  : button('Switch on', { small: true, variant: 'secondary', onClick: (b) => toggle(s, true, b) }),
            },
          ],
          shops,
          'No shops yet. Switch one on, or they appear here when their first parcel arrives.',
        ),
      );
    } catch (error) {
      count.textContent = '—';
      list.error(error);
    }
  };

  const toggle = async (s: Shop, on: boolean, b: HTMLButtonElement) => {
    const who = s.name ?? s.client_id;
    const question = on
      ? `Switch Logistics on for ${who} in Inventory?`
      : `Switch Logistics off for ${who} in Inventory?\n\nInventory will refuse our updates for its parcels from then on, so finish open parcels first.`;
    if (!await ask(question)) return;
    void withBusy(b, async () => {
      try {
        await (on ? switchShopOn(s.client_id) : switchShopOff(s.client_id));
        notice.show(alertBox('success', `Logistics is ${on ? 'on' : 'off'} for ${who}.`));
        await load();
      } catch (error) {
        notice.error(error);
      }
    });
  };

  const add = button('Switch a shop on', {
    icon: 'plus',
    onClick: () =>
      openModal('Switch a shop on', (close) =>
        switchOnForm((shop) => {
          close();
          notice.show(alertBox('success', `Logistics is on for ${shop.name ?? shop.client_id}.`));
          void load();
        }),
      'md'),
  });

  void load();
  return panel('Shops', [count, iconButton('refresh', 'Refresh', { onClick: (b) => withBusy(b, load) }), add], notice.el, list.el);
}

// ---------- Products ----------

function productCard(p: Product): HTMLElement {
  const variant = p.variant ? Object.entries(p.variant).map(([k, v]) => `${k}: ${v}`).join(', ') : '';
  return card(
    p.name,
    h(
      'div',
      { class: 'toolbar' },
      keyValues([
        ['SKU', p.sku],
        ['Price', `${rupees(p.selling_price)}${p.mrp ? ` (MRP ${rupees(p.mrp)})` : ''}`],
        ['Status', p.is_active === false ? badge('Not for sale', 'off') : badge('Active', 'ok')],
        ['In stock', dash(p.stock_quantity)],
        ['By store', p.stock_by_location?.length ? p.stock_by_location.map((s) => `${s.name}: ${s.available}`).join(' · ') : '—'],
        ['Variant', variant || '—'],
        ['GST', p.tax_rate === null || p.tax_rate === undefined ? 'Not set' : `${p.tax_rate}%`],
        ['HSN', p.hsn_code ?? 'Not set'],
        ['Category', dash(p.category)],
        ['Product code', dash(p.product_code)],
        ['Updated', formatDate(p.updated_at)],
      ]),
      p.image_url ? h('img', { src: p.image_url, alt: p.name, width: 120, loading: 'lazy' }) : null,
    ),
  );
}

// Every active product of the shop, 100 a page; "Load more" asks for the next page.
function allProducts(shop: ReturnType<typeof shopInput>): HTMLElement {
  const result = resultArea();
  const submit = button('Show products', { icon: 'search', type: 'submit' });
  const form = h(
    'form',
    { class: 'form-row' },
    field('Store', h('input', { name: 'location_id', placeholder: 'Optional location_id' }), 'Stock of one store only'),
    field('Changed since', h('input', { name: 'updated_since', type: 'date' }), 'Optional: only products changed after this'),
    submit,
  );
  let rows: Product[] = [];

  const render = (next: string | null, query: { location_id?: string; updated_since?: string }) => {
    const more = next
      ? button('Load more', {
          variant: 'secondary',
          onClick: (b) => void withBusy(b, () => load(query, next)),
        })
      : null;
    result.show(
      h('p', { class: 'muted' }, `${rows.length} product${rows.length === 1 ? '' : 's'}${next ? ' so far' : ''}`),
      table<Product>(
        [
          { label: 'Product', value: (p) => h('div', {}, h('strong', {}, p.name), h('div', { class: 'muted' }, p.sku)) },
          { label: 'Price', value: (p) => rupees(p.selling_price), align: 'right' },
          { label: 'In stock', value: (p) => dash(p.stock_quantity), align: 'right' },
          { label: 'By store', value: (p) => (p.stock_by_location?.length ? p.stock_by_location.map((s) => `${s.name}: ${s.available}`).join(' · ') : '—'), wrap: true },
          { label: 'HSN', value: (p) => p.hsn_code ?? 'Not set' },
          { label: 'Updated', value: (p) => formatDate(p.updated_at) },
        ],
        rows,
        'No active products',
      ),
      more ? h('div', { class: 'actions' }, more) : null,
    );
  };

  const load = async (query: { location_id?: string; updated_since?: string }, cursor?: string) => {
    const clientId = shop.input.value.trim();
    if (!clientId) return result.show(alertBox('error', 'Choose a shop first.'));
    try {
      const page = await listAllProducts(clientId, { ...query, cursor, limit: 100 });
      rows = cursor ? [...rows, ...page.products] : page.products;
      render(page.next_cursor, query);
    } catch (error) {
      result.error(error);
    }
  };

  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const v = formValues(form);
    const query: { location_id?: string; updated_since?: string } = {};
    if (v.location_id) query.location_id = v.location_id;
    if (v.updated_since) query.updated_since = new Date(v.updated_since).toISOString(); // local time → UTC
    rows = [];
    void withBusy(submit, () => load(query));
  });
  return h('div', { class: 'stack' }, form, result.el);
}

function bySku(shop: ReturnType<typeof shopInput>): HTMLElement {
  const result = resultArea();
  const submit = button('Look up', { icon: 'search', type: 'submit' });
  const form = h(
    'form',
    { class: 'form-row' },
    field('SKU', h('input', { name: 'skus', required: true, placeholder: 'SAR-MAR-001, KUR-IND-M' }), 'One, or up to 50 separated by commas'),
    field('Store', h('input', { name: 'location_id', placeholder: 'Optional location_id' }), 'Stock of one store only'),
    submit,
  );
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const clientId = shop.input.value.trim();
    if (!clientId) return result.show(alertBox('error', 'Choose a shop first.'));
    const { skus, location_id } = formValues(form);
    const list = skus.split(',').map((s) => s.trim()).filter(Boolean);
    void withBusy(submit, async () => {
      try {
        if (list.length === 1) {
          result.show(productCard(await getProduct(clientId, list[0], location_id || undefined)));
        } else {
          const data = await getProducts(clientId, list.join(','), location_id || undefined);
          result.show(
            h('div', { class: 'stack' }, data.not_found.length ? alertBox('warning', `Not found: ${data.not_found.join(', ')}`) : null, ...data.products.map(productCard)),
          );
        }
      } catch (error) {
        result.error(error);
      }
    });
  });
  return h('div', { class: 'stack' }, form, result.el);
}

function search(shop: ReturnType<typeof shopInput>): HTMLElement {
  const result = resultArea();
  const submit = button('Search', { icon: 'search', type: 'submit' });
  const form = h('form', { class: 'form-row' }, field('Name, SKU, colour or code', h('input', { name: 'q', required: true, minlength: 2, placeholder: 'saree' })), submit);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const clientId = shop.input.value.trim();
    if (!clientId) return result.show(alertBox('error', 'Choose a shop first.'));
    void withBusy(submit, async () => {
      try {
        const hits = await searchProducts(clientId, formValues(form).q, 25);
        result.show(
          table<ProductHit>(
            [
              { label: 'Product', value: (p) => h('div', {}, h('strong', {}, p.name), h('div', { class: 'muted' }, p.sku)) },
              { label: 'Variant', value: (p) => (p.variant ? Object.values(p.variant).join(' · ') : '—') },
              { label: 'Price', value: (p) => rupees(p.selling_price), align: 'right' },
              { label: '', value: (p) => (p.image_url ? externalLink(p.image_url, 'Photo') : null) },
            ],
            hits,
            'No active products match',
          ),
        );
      } catch (error) {
        result.error(error);
      }
    });
  });
  return h('div', { class: 'stack' }, form, result.el);
}

function productsPanel(): HTMLElement {
  const shop = shopInput({ 'aria-label': 'Shop' });
  void shop.shops.then((rows) => {
    const first = rows.find((s) => s.enabled);
    if (!shop.input.value && first) shop.input.value = first.client_id;
  });
  return panel(
    'Products in Inventory',
    [],
    h('p', { class: 'muted' }, "Read live from the shop's Inventory. A shop only sees its own SKUs."),
    h('div', { class: 'form-row' }, field('Shop', shop.el)),
    tabs([
      { label: 'All products', render: () => allProducts(shop) },
      { label: 'By SKU', render: () => bySku(shop) },
      { label: 'Search', render: () => search(shop) },
    ]),
  );
}

export function renderShopsPage(): HTMLElement {
  return page('Shops & products', shopsPanel(), productsPanel());
}
