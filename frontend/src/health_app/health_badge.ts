import { badge } from '../core/components';
import { getHealth } from './api';

// Header badge showing whether the backend is reachable (GET /).
export function renderHealthBadge(): HTMLElement {
  const el = badge('Checking backend…');
  getHealth()
    .then((health) => el.replaceWith(badge(`Backend online · v${health.version}`, 'ok')))
    .catch(() => el.replaceWith(badge('Backend offline', 'off')));
  return el;
}
