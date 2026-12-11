import { h } from './core/dom';
import { icon } from './core/layout/icons';
import { renderShell, type Section } from './core/layout/shell';
import { button, errorBox } from './core/components';
import { row } from './core/ui';
import { dressControls } from './core/controls';
import { ApiError } from './core/http';
import { session } from './core/session';
import { renderPincodePage } from './pincode_app/page';
import { renderQuotesPage } from './logistics_app/page';
import { renderShipPage } from './logistics_app/ship_page';
import { renderAuthPage } from './shiprocket_app/shiprocket_auth_app/page';
import { renderPickupPage } from './shiprocket_app/shiprocket_pickup_app/page';
import { renderServiceabilityPage } from './shiprocket_app/shiprocket_serviceability_app/page';
import { renderOrdersPage } from './shiprocket_app/shiprocket_orders_app/page';
import { renderReturnsPage } from './shiprocket_app/shiprocket_returns_app/page';
import { renderShipmentsPage as renderShiprocketShipmentsPage } from './shiprocket_app/shiprocket_shipments_app/page';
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
import { getMe, getSignInState } from './staff_app/api';
import { renderFirstPassword, renderLogin } from './staff_app/login_page';
import { renderPeoplePage } from './staff_app/people_page';
import type { Person } from './staff_app/types';
import { renderTodayPage, waiting } from './work_app/today_page';
import { renderWalletsPage } from './work_app/wallets_page';
import { renderPaymentsPage } from './work_app/payments_page';
import { renderWeightPage } from './work_app/weight_page';
import { renderCodPage } from './work_app/cod_page';
import { renderPickupsPage } from './work_app/pickups_page';
import { renderStoreAddressesPage } from './work_app/stores_page';
import { renderShipmentsPage } from './work_app/shipments_page';
import { renderSettingsPage } from './work_app/settings_page';

interface Page {
  path: string;
  label: string;
  render: (params: URLSearchParams) => HTMLElement;
}
interface Part extends Section {
  pages: Page[]; // two or more: shown as tabs under the title
  ownersOnly?: boolean; // the server refuses the others too
}

// The courier pages: for looking something up at the partner itself. One list, so they do not fill the menu.
const COURIERS: { title: string; says: string; pages: Page[] }[] = [
  { title: 'By hand', says: '', pages: [
    { path: 'logistics/ship', label: 'Book a parcel', render: renderShipPage },
    { path: 'logistics/quotes', label: 'Compare prices', render: renderQuotesPage },
    { path: 'pincode', label: 'Find a PIN code', render: renderPincodePage },
  ] },
  { title: 'Shiprocket', says: '', pages: [
    { path: 'shiprocket/orders', label: 'Orders', render: renderOrdersPage },
    { path: 'shiprocket/shipments', label: 'Shipments', render: renderShiprocketShipmentsPage },
    { path: 'shiprocket/returns', label: 'Returns', render: renderReturnsPage },
    { path: 'shiprocket/account', label: 'Account and wallet', render: renderAccountPage },
    { path: 'shiprocket/pickup-locations', label: 'Pickup addresses', render: renderPickupPage },
    { path: 'shiprocket/serviceability', label: 'Who delivers where', render: renderServiceabilityPage },
    { path: 'shiprocket/products', label: 'Products', render: renderProductsPage },
    { path: 'shiprocket/countries', label: 'Countries and PIN codes', render: renderCountriesPage },
    { path: 'shiprocket/auth', label: 'Login', render: renderAuthPage },
  ] },
  { title: 'iThink', says: '', pages: [
    { path: 'ithink/orders', label: 'Orders', render: renderIThinkOrdersPage },
    { path: 'ithink/tracking', label: 'Tracking and labels', render: renderIThinkShippingPage },
    { path: 'ithink/remittance', label: 'COD payouts', render: renderIThinkRemittancePage },
    { path: 'ithink/warehouses', label: 'Warehouses', render: renderIThinkWarehousePage },
    { path: 'ithink/rates', label: 'PIN codes and prices', render: renderIThinkRatesPage },
    { path: 'ithink/stores', label: 'Stores', render: renderIThinkStorePage },
  ] },
];

// To add a page: put it in a part (a tab), or make a new part (an item in the menu).
const PARTS: Part[] = [
  { id: 'today', label: 'Today', icon: 'home', path: 'today', pages: [{ path: 'today', label: 'Today', render: renderTodayPage }] },
  { id: 'parcels', label: 'Parcels', icon: 'package', path: 'parcels/shops', pages: [{ path: 'parcels/shops', label: 'Shops', render: renderParcelsPage }, { path: 'parcels/boutiques', label: 'Boutiques', render: renderShipmentsPage }] },
  { id: 'wallets', label: 'Wallets', icon: 'wallet', path: 'wallets', pages: [{ path: 'wallets', label: 'Wallets', render: renderWalletsPage }, { path: 'wallets/payments', label: 'Payments', render: renderPaymentsPage }, { path: 'wallets/weight', label: 'Extra weight', render: renderWeightPage }] },
  { id: 'cod', label: 'COD cash', icon: 'cash', path: 'cod', pages: [{ path: 'cod', label: 'COD cash', render: renderCodPage }] },
  { id: 'clients', label: 'Clients', icon: 'store', path: 'clients/pickups', pages: [{ path: 'clients/pickups', label: 'Boutique addresses', render: renderPickupsPage }, { path: 'clients/addresses', label: 'Store addresses', render: renderStoreAddressesPage }, { path: 'clients/shops', label: 'Shops', render: renderShopsPage }, { path: 'clients/stores', label: 'Link by hand', render: renderStoresPage }] },
  { id: 'couriers', label: 'Couriers', icon: 'truck', path: 'couriers', pages: [{ path: 'couriers', label: 'Couriers', render: renderCouriersPage }] },
  { id: 'settings', label: 'Settings', icon: 'settings', path: 'settings', pages: [{ path: 'settings', label: 'Settings', render: renderSettingsPage }] },
  { id: 'people', label: 'People', icon: 'users', path: 'people', pages: [{ path: 'people', label: 'People', render: renderPeoplePage }], ownersOnly: true },
];

function renderCouriersPage(): HTMLElement {
  return h('div', { class: 'page' }, h('header', { class: 'page-header' }, h('h1', {}, 'Couriers')),
    ...COURIERS.flatMap((g) => [h('h2', {}, g.title), h('div', { class: 'rows' }, ...g.pages.map((p) => row({ title: p.label, side: icon('chevronRight', 16), onOpen: () => (location.hash = `#/${p.path}`) })))]));
}

/** Who is here? The app for someone signed in (or a development server without keys), else the sign-in. */
export async function startApp(root: HTMLElement): Promise<void> {
  dressControls();
  await enter(root);
}

async function enter(root: HTMLElement): Promise<void> {
  const open = (person: Person, typed?: string) => {
    session.setPerson(person);
    if (person.must_change_password) root.replaceChildren(renderFirstPassword(person, (p) => open(p), typed));
    else mountApp(root);
  };
  root.replaceChildren(h('main', { class: 'gate' }, h('p', { class: 'muted' }, 'Opening…')));
  try {
    const state = await getSignInState();
    if (!state.sign_in_required) return mountApp(root);
    if (!session.token()) {
      document.title = 'Sign in · ScaleEzy Logistics';
      root.replaceChildren(renderLogin(state.ready, open));
      return;
    }
    open(await getMe());
  } catch (error) {
    if (error instanceof ApiError && error.status === 401) return; // the page is loading again, to the sign-in
    root.replaceChildren(h('main', { class: 'gate' }, h('div', { class: 'stack' }, errorBox(error, 'The page could not be opened'), button('Try again', { onClick: () => void enter(root) }))));
  }
}

function mountApp(root: HTMLElement): void {
  // Nobody to manage without sign-ins (a development server).
  const parts = PARTS.filter((p) => !p.ownersOnly || session.person()?.role === 'owner');
  const shell = renderShell(parts);
  const main = h('main', { class: 'content' });
  root.replaceChildren(h('div', { class: 'layout' }, shell.menu, main, shell.bar));

  const render = () => {
    const [path, query] = location.hash.replace(/^#\//, '').split('?');
    const courier = COURIERS.flatMap((g) => g.pages).find((p) => p.path === path);
    const part = courier ? parts.find((p) => p.id === 'couriers')! : parts.find((p) => p.pages.some((x) => x.path === path)) ?? parts[0];
    const page = courier ?? part.pages.find((p) => p.path === path) ?? part.pages[0];
    document.querySelectorAll('dialog').forEach((d) => d.close()); // a popup belongs to the page it was opened on
    const body = page.render(new URLSearchParams(query));
    if (courier) body.prepend(h('a', { class: 'back', href: '#/couriers' }, icon('chevronLeft', 16), 'Couriers'));
    else if (part.pages.length > 1) body.querySelector('.page-header')?.remove(); // the old page's own title
    main.replaceChildren(part.pages.length > 1
      ? h('div', { class: 'page' }, h('header', { class: 'page-header' }, h('h1', {}, part.label)), h('nav', { class: 'sub', 'aria-label': part.label }, ...part.pages.map((p) => h('a', { href: `#/${p.path}`, 'aria-current': p === page ? 'page' : null }, p.label))), body)
      : body);
    main.scrollTop = 0;
    main.querySelector('.sub [aria-current]')?.scrollIntoView({ block: 'nearest', inline: 'center' });
    shell.setActive(part.id);
    document.title = `${page.label} · ScaleEzy Logistics`;
  };
  const count = () => void waiting().then((n) => { shell.setCount('today', n.today); shell.setCount('wallets', n.wallets); shell.setCount('clients', n.clients); }).catch(() => undefined);

  window.addEventListener('hashchange', render);
  window.addEventListener('work-changed', count);
  setInterval(() => document.hidden || count(), 60_000);
  render();
  count();
}
