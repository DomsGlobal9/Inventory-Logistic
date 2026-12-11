import { h } from './core/dom';
import type { IconName } from './core/layout/icons';
import { isSidebarCollapsed, renderSidebar, saveSidebarCollapsed, type NavGroup } from './core/layout/sidebar';
import { renderPincodePage } from './pincode_app/page';
import { renderQuotesPage } from './logistics_app/page';
import { renderShipPage } from './logistics_app/ship_page';
import { renderAuthPage } from './shiprocket_app/shiprocket_auth_app/page';
import { renderPickupPage } from './shiprocket_app/shiprocket_pickup_app/page';
import { renderServiceabilityPage } from './shiprocket_app/shiprocket_serviceability_app/page';
import { renderOrdersPage } from './shiprocket_app/shiprocket_orders_app/page';
import { renderReturnsPage } from './shiprocket_app/shiprocket_returns_app/page';
import { renderShipmentsPage } from './shiprocket_app/shiprocket_shipments_app/page';
import { renderProductsPage } from './shiprocket_app/shiprocket_products_app/page';
import { renderAccountPage } from './shiprocket_app/shiprocket_account_app/page';
import { renderCountriesPage } from './shiprocket_app/shiprocket_countries_app/page';
import { renderIThinkOrdersPage } from './ithink_app/ithink_orders_app/page';
import { renderIThinkShippingPage } from './ithink_app/ithink_shipping_app/page';
import { renderIThinkWarehousePage } from './ithink_app/ithink_warehouse_app/page';
import { renderIThinkRatesPage } from './ithink_app/ithink_rates_app/page';
import { renderIThinkRemittancePage } from './ithink_app/ithink_remittance_app/page';
import { renderIThinkStorePage } from './ithink_app/ithink_store_app/page';
import { renderParcelsPage } from './inventory_app/parcels_page';
import { renderStoresPage } from './inventory_app/stores_page';
import { renderShopsPage } from './inventory_app/shops_page';
import { renderWalletsPage } from './wallet_app/page';
import { alertBox, button, errorBox } from './core/components';
import { ApiError } from './core/http';
import { session } from './core/session';
import { getMe, getSignInState } from './staff_app/api';
import { renderFirstPassword, renderLogin } from './staff_app/login_page';
import { renderPeoplePage } from './staff_app/people_page';
import type { Person } from './staff_app/types';

interface Route {
  path: string;
  label: string;
  icon: IconName;
  group: string;
  render: () => HTMLElement;
  ownersOnly?: boolean; // the server refuses the others too
}

// To add a page: create <name>_app/page.ts and register it here (the sidebar follows this order and grouping).
const allRoutes: Route[] = [
  { group: 'Logistics', path: 'logistics/ship', label: 'Ship an order', icon: 'truck', render: renderShipPage },
  { group: 'Logistics', path: 'logistics/quotes', label: 'Compare rates', icon: 'scale', render: renderQuotesPage },
  { group: 'Logistics', path: 'pincode', label: 'Pincode lookup', icon: 'mapPin', render: renderPincodePage },
  { group: 'Boutiques', path: 'boutiques/wallets', label: 'Wallets', icon: 'wallet', render: renderWalletsPage },
  { group: 'Inventory', path: 'inventory/parcels', label: 'Parcels', icon: 'package', render: renderParcelsPage },
  { group: 'Inventory', path: 'inventory/stores', label: 'Store mapping', icon: 'warehouse', render: renderStoresPage },
  { group: 'Inventory', path: 'inventory/shops', label: 'Shops & products', icon: 'store', render: renderShopsPage },
  { group: 'Shiprocket', path: 'shiprocket/auth', label: 'Session', icon: 'key', render: renderAuthPage },
  { group: 'Shiprocket', path: 'shiprocket/pickup-locations', label: 'Pickup locations', icon: 'warehouse', render: renderPickupPage },
  { group: 'Shiprocket', path: 'shiprocket/serviceability', label: 'Serviceability', icon: 'truck', render: renderServiceabilityPage },
  { group: 'Shiprocket', path: 'shiprocket/orders', label: 'Orders', icon: 'bag', render: renderOrdersPage },
  { group: 'Shiprocket', path: 'shiprocket/returns', label: 'Returns', icon: 'undo', render: renderReturnsPage },
  { group: 'Shiprocket', path: 'shiprocket/shipments', label: 'Shipments', icon: 'package', render: renderShipmentsPage },
  { group: 'Shiprocket', path: 'shiprocket/products', label: 'Products & inventory', icon: 'tag', render: renderProductsPage },
  { group: 'Shiprocket', path: 'shiprocket/account', label: 'Account & wallet', icon: 'wallet', render: renderAccountPage },
  { group: 'Shiprocket', path: 'shiprocket/countries', label: 'Countries & PIN codes', icon: 'globe', render: renderCountriesPage },
  { group: 'iThink', path: 'ithink/orders', label: 'Orders', icon: 'bag', render: renderIThinkOrdersPage },
  { group: 'iThink', path: 'ithink/tracking', label: 'Tracking & labels', icon: 'route', render: renderIThinkShippingPage },
  { group: 'iThink', path: 'ithink/warehouses', label: 'Warehouses', icon: 'warehouse', render: renderIThinkWarehousePage },
  { group: 'iThink', path: 'ithink/rates', label: 'Pincode & rates', icon: 'tag', render: renderIThinkRatesPage },
  { group: 'iThink', path: 'ithink/remittance', label: 'COD remittance', icon: 'wallet', render: renderIThinkRemittancePage },
  { group: 'iThink', path: 'ithink/stores', label: 'Stores', icon: 'store', render: renderIThinkStorePage },
  { group: 'ScaleEzy', path: 'staff/people', label: 'People', icon: 'users', render: renderPeoplePage, ownersOnly: true },
];

// Nobody to manage without sign-ins (a development server).
const mayOpen = (r: Route) => !r.ownersOnly || session.person()?.role === 'owner';
let routes = allRoutes;

const currentRoute = (): Route => routes.find((r) => `#/${r.path}` === location.hash) ?? routes[0];

const navGroups = (): NavGroup[] =>
  [...new Set(routes.map((r) => r.group))].map((title) => ({
    title,
    items: routes.filter((r) => r.group === title).map(({ path, label, icon }) => ({ path, label, icon })),
  }));

/** Who is here? The app for someone signed in (or a development server without keys), else the sign-in. */
export async function startApp(root: HTMLElement): Promise<void> {
  const open = (person: Person, typed?: string) => {
    session.setPerson(person);
    if (person.must_change_password) root.replaceChildren(renderFirstPassword(person, (p) => open(p), typed));
    else mountApp(root);
  };
  const ask = (ready: boolean) => {
    document.title = 'Sign in · Scaleezy Logistics';
    root.replaceChildren(renderLogin(ready, open));
  };
  root.replaceChildren(h('main', { class: 'gate' }, alertBox('info', 'Opening…')));
  try {
    const state = await getSignInState();
    if (!state.sign_in_required) return mountApp(root);
    if (!session.token()) return ask(state.ready);
    open(await getMe());
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return; // the page is loading again, to the sign-in
    root.replaceChildren(h('main', { class: 'gate' }, h('div', { class: 'stack' }, errorBox(error, 'The page could not be opened'),
      button('Try again', { icon: 'refresh', onClick: () => void startApp(root) }))));
  }
}

function mountApp(root: HTMLElement): void {
  routes = allRoutes.filter(mayOpen);
  // No top bar: the sidebar holds the brand, navigation and Settings; only .content scrolls.
  const main = h('main', { class: 'content' });
  const layout = h('div', { class: 'layout' });
  const sidebar = renderSidebar(navGroups(), {
    collapsed: isSidebarCollapsed(),
    onToggle: () => {
      const collapsed = layout.classList.toggle('is-collapsed');
      saveSidebarCollapsed(collapsed);
      return collapsed;
    },
  });
  layout.append(sidebar.el, main);
  layout.classList.toggle('is-collapsed', isSidebarCollapsed());

  const render = () => {
    const route = currentRoute();
    sidebar.setActive(route.path);
    main.replaceChildren(route.render());
    main.scrollTop = 0; // each page starts at the top (only the content area scrolls)
    document.title = `${route.label} · Scaleezy Logistics`;
  };

  root.replaceChildren(layout);
  window.addEventListener('hashchange', render);
  render();
}
