import { h } from '../../core/dom';
import { alertBox, badge, button, dash, formatDate, iconButton, keyValues, page, panel, resultArea, withBusy } from '../../core/components';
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

  const loginButton = button('Log in', {
    icon: 'logIn',
    onClick: (b) =>
      withBusy(b, async () => {
        try {
          const status = await login();
          result.show(renderStatus(status, status.message));
        } catch (error) {
          result.error(error);
        }
      }),
  });
  const logoutButton = button('Log out', {
    icon: 'logOut',
    variant: 'secondary',
    onClick: (b) =>
      withBusy(b, async () => {
        try {
          await refresh((await logout()).message);
        } catch (error) {
          result.error(error);
        }
      }),
  });
  const statusButton = iconButton('refresh', 'Refresh status', { onClick: (b) => withBusy(b, () => refresh()) });

  result.loading();
  void refresh();

  return page('Shiprocket session', panel('Session', [statusButton, logoutButton, loginButton], result.el));
}
