import { badge } from '../core/components';
import { getHealth } from './api';

// Badge showing whether the backend is reachable (GET /). Used in Settings.
export function renderHealthBadge(): HTMLElement {
  const el = badge('Checking…');
  getHealth()
    .then((health) => el.replaceWith(badge(`Online · v${health.version}`, 'ok')))
    .catch(() => el.replaceWith(badge('Offline', 'off')));
  return el;
}
