import { h } from '../../core/dom';
import { alertBox, badge, card, dash, formatDate, keyValues, page, resultArea, withBusy } from '../../core/components';
import { getAuthStatus, login, logout } from './api';
import type { ShiprocketAuthStatus } from './types';

function renderStatus(status: ShiprocketAuthStatus, notice?: string): HTMLElement {
  return h(
    'div',
    { class: 'stack' },
    notice ? alertBox('success', notice) : null,
    keyValues([
      ['Session', status.authenticated ? badge('Active', 'ok') : badge('Not logged in', 'off')],
      ['API user', dash(status.email)],
      ['Company ID', dash(status.company_id)],
      ['Logged in at', formatDate(status.issued_at)],
      ['Token expires', formatDate(status.expires_at)],
      ['Auto-refresh after', formatDate(status.refresh_after)],
    ]),
  );
}

export function renderAuthPage(): HTMLElement {
  const result = resultArea();

  const refresh = async (notice?: string) => {
    try {
      result.show(renderStatus(await getAuthStatus(), notice));
    } catch (error) {
      result.error(error);
    }
  };

  const loginButton = h('button', { type: 'button', class: 'btn' }, 'Log in');
  const logoutButton = h('button', { type: 'button', class: 'btn btn-secondary' }, 'Log out');
  const statusButton = h('button', { type: 'button', class: 'btn btn-ghost' }, 'Refresh status');

  loginButton.addEventListener('click', () =>
    withBusy(loginButton, async () => {
      try {
        const status = await login();
        result.show(renderStatus(status, status.message));
      } catch (error) {
        result.error(error);
      }
    }),
  );
  logoutButton.addEventListener('click', () =>
    withBusy(logoutButton, async () => {
      try {
        await refresh((await logout()).message);
      } catch (error) {
        result.error(error);
      }
    }),
  );
  statusButton.addEventListener('click', () => withBusy(statusButton, () => refresh()));

  result.loading();
  void refresh();

  return page(
    'Shiprocket session',
    'The backend logs in with the API user from .env and caches the token. Other pages log in automatically when needed.',
    card('Session', h('div', { class: 'actions' }, loginButton, logoutButton, statusButton), result.el),
  );
}
