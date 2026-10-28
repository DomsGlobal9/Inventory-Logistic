import { h } from '../../core/dom';
import { badge, card, dash, keyValues, openModal, page, resultArea, table } from '../../core/components';
import { pager } from '../../core/pagination';
import { getProduct, listInventory, listProducts } from './api';
import type { InventoryItem, Product } from './types';

const rupees = (value: number | null) => (value === null ? '—' : `₹${value.toFixed(2)}`);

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
  });
}

export function renderProductsPage(): HTMLElement {
  const products = resultArea();
  const inventory = resultArea();

  const loadProducts = async (pageNumber = 1) => {
    products.loading();
    try {
      const data = await listProducts(pageNumber);
      products.show(
        table<Product>(
          [
            { label: 'Product', value: (p) => h('div', {}, h('strong', {}, dash(p.name)), h('div', { class: 'muted' }, dash(p.sku))) },
            { label: 'Category', value: (p) => dash(p.category_name) },
            { label: 'MRP', value: (p) => rupees(p.mrp), align: 'right' },
            { label: 'Qty', value: (p) => dash(p.quantity), align: 'right' },
            { label: 'Weight', value: (p) => dash(p.weight) },
            { label: 'Status', value: (p) => badge(dash(p.status), p.status === 'ACTIVE' ? 'ok' : 'neutral') },
            {
              label: '',
              value: (p) => {
                const view = h('button', { type: 'button', class: 'btn btn-ghost btn-sm' }, 'View');
                view.addEventListener('click', () => p.id && showProduct(p.id));
                return view;
              },
            },
          ],
          data.products,
          'No products. Shiprocket adds one for each new SKU in an order.',
        ),
        pager(data.pagination, (n) => void loadProducts(n), 'product'),
      );
    } catch (error) {
      products.error(error);
    }
  };

  const loadInventory = async (pageNumber = 1) => {
    inventory.loading();
    try {
      const data = await listInventory(pageNumber);
      inventory.show(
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
        pager(data.pagination, (n) => void loadInventory(n), 'SKU'),
      );
    } catch (error) {
      inventory.error(error);
    }
  };

  void loadProducts();
  void loadInventory();

  return page(
    'Products & inventory',
    "Shiprocket's product catalogue and stock per SKU (read-only). Blocked = reserved by open orders.",
    card('Products', products.el),
    card('Inventory', inventory.el),
  );
}
