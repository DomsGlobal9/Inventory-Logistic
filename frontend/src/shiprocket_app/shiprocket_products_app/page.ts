import { h } from '../../core/dom';
import { badge, dash, keyValues, openModal, page, resultArea, rupees, table, tabs, viewButton } from '../../core/components';
import { pager } from '../../core/pagination';
import { getProduct, listInventory, listProducts } from './api';
import type { InventoryItem, Product } from './types';

function showProduct(productId: number): void {
  openModal(`Product #${productId}`, () => {
    const area = resultArea();
    area.loading();
    getProduct(productId)
      .then((p) =>
        area.show(
          keyValues([
            ['Name', dash(p.name)],
            ['SKU', dash(p.sku)],
            ['Status', badge(dash(p.status), p.status === 'ACTIVE' ? 'ok' : 'neutral')],
            ['Category', dash(p.category_name)],
            ['HSN', dash(p.hsn)],
            ['MRP / cost', `${rupees(p.mrp)} / ${rupees(p.cost_price)}`],
            ['Quantity', dash(p.quantity)],
            ['Weight / size', `${dash(p.weight)} · ${dash(p.dimensions)}`],
            ['Created', dash(p.created_at)],
          ]),
        ),
      )
      .catch((error) => area.error(error));
    return area.el;
  }, 'md');
}

function productsTab(): HTMLElement {
  const area = resultArea();
  const load = async (pageNumber = 1) => {
    area.loading();
    try {
      const data = await listProducts(pageNumber);
      area.show(
        table<Product>(
          [
            { label: 'Product', value: (p) => h('div', {}, h('strong', {}, dash(p.name)), h('div', { class: 'muted' }, dash(p.sku))) },
            { label: 'Category', value: (p) => dash(p.category_name) },
            { label: 'MRP', value: (p) => rupees(p.mrp), align: 'right' },
            { label: 'Qty', value: (p) => dash(p.quantity), align: 'right' },
            { label: 'Weight', value: (p) => dash(p.weight) },
            { label: 'Status', value: (p) => badge(dash(p.status), p.status === 'ACTIVE' ? 'ok' : 'neutral') },
            { label: '', value: (p) => viewButton(() => p.id && showProduct(p.id)), align: 'right' },
          ],
          data.products,
          'No products yet',
        ),
        pager(data.pagination, (n) => void load(n), 'product'),
      );
    } catch (error) {
      area.error(error);
    }
  };
  void load();
  return area.el;
}

function inventoryTab(): HTMLElement {
  const area = resultArea();
  const load = async (pageNumber = 1) => {
    area.loading();
    try {
      const data = await listInventory(pageNumber);
      area.show(
        table<InventoryItem>(
          [
            { label: 'Product', value: (i) => h('div', {}, h('strong', {}, dash(i.name)), h('div', { class: 'muted' }, dash(i.sku))) },
            { label: 'Total', value: (i) => dash(i.total_quantity), align: 'right' },
            { label: 'Available', value: (i) => dash(i.available_quantity), align: 'right' },
            { label: 'Blocked', value: (i) => dash(i.blocked_quantity), align: 'right' },
            { label: 'Updated', value: (i) => dash(i.updated_on) },
          ],
          data.inventory,
          'No inventory',
        ),
        pager(data.pagination, (n) => void load(n), 'SKU'),
      );
    } catch (error) {
      area.error(error);
    }
  };
  void load();
  return area.el;
}

export function renderProductsPage(): HTMLElement {
  return page(
    'Products & inventory',
    h('section', { class: 'card' }, tabs([
      { label: 'Products', render: productsTab },
      { label: 'Inventory', render: inventoryTab },
    ])),
  );
}
