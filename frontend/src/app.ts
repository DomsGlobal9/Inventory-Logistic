import { h } from './core/dom';
import { renderHealthBadge } from './health_app/health_badge';
import { renderPincodePage } from './pincode_app/page';
import { renderAuthPage } from './shiprocket_app/shiprocket_auth_app/page';
import { renderPickupPage } from './shiprocket_app/shiprocket_pickup_app/page';
import { renderServiceabilityPage } from './shiprocket_app/shiprocket_serviceability_app/page';
import { renderOrdersPage } from './shiprocket_app/shiprocket_orders_app/page';

interface Route {
  path: string;
  label: string;
  render: () => HTMLElement;
}

// To add a page: create <name>_app/page.ts and register it here.
const routes: Route[] = [
  { path: 'pincode', label: 'Pincode lookup', render: renderPincodePage },
  { path: 'shiprocket/auth', label: 'Shiprocket session', render: renderAuthPage },
  { path: 'shiprocket/pickup-locations', label: 'Pickup locations', render: renderPickupPage },
  { path: 'shiprocket/serviceability', label: 'Serviceability', render: renderServiceabilityPage },
  { path: 'shiprocket/orders', label: 'Orders', render: renderOrdersPage },
];

const currentRoute = (): Route => routes.find((r) => `#/${r.path}` === location.hash) ?? routes[0];

export function mountApp(root: HTMLElement): void {
  const links = routes.map((r) => h('a', { href: `#/${r.path}` }, r.label));
  const main = h('main', { class: 'content' });

  const render = () => {
    const route = currentRoute();
    links.forEach((link, i) => link.toggleAttribute('aria-current', routes[i] === route));
    main.replaceChildren(route.render());
    document.title = `${route.label} · Scaleezy Logistics`;
  };

  root.replaceChildren(
    h(
      'header',
      { class: 'topbar' },
      h('a', { class: 'brand', href: '#/' }, 'Scaleezy ', h('span', {}, 'Logistics')),
      renderHealthBadge(),
    ),
    h('div', { class: 'layout' }, h('nav', { class: 'sidebar', 'aria-label': 'Sections' }, ...links), main),
  );

  window.addEventListener('hashchange', render);
  render();
}
