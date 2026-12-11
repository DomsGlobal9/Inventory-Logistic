import { h } from '../dom';
import { button as makeButton, withBusy } from '../components';
import { session } from '../session';
import { signOut } from '../../staff_app/api';
import { openPasswordChange } from '../../staff_app/password_form';
import { getTheme, setTheme, type Theme } from '../theme';
import { renderHealthBadge } from '../../health_app/health_badge';
import { icon } from './icons';

/** The button at the foot of the sidebar, with the name of who is signed in, and its panel: password, sign out,
 *  backend status, light / dark theme. */
export function renderSettings(): HTMLElement {
  const person = session.person();
  const title = person ? `${person.name}: account and settings` : 'Settings';
  const button = h('button', { type: 'button', class: 'nav-link nav-button', title, 'aria-expanded': 'false', 'aria-controls': 'settings-panel' },
    icon(person ? 'user' : 'settings'), h('span', { class: 'nav-label' }, person ? person.name : 'Settings'));

  const account = person
    ? h('div', { class: 'account' },
        h('div', {}, h('strong', {}, person.name), h('div', { class: 'muted' }, person.email)),
        h('div', { class: 'actions' },
          makeButton('Change password', { variant: 'secondary', small: true, icon: 'key', onClick: () => { setOpen(false); openPasswordChange(); } }),
          makeButton('Sign out', { variant: 'secondary', small: true, icon: 'logOut', onClick: (b) => void withBusy(b, async () => {
            await signOut().catch(() => undefined); // the server may be away: this browser forgets the sign-in anyway
            session.end();
          }) })))
    : null;

  // Backend status, re-checked each time the panel opens.
  const status = h('div', { class: 'settings-value' });
  const checkStatus = () => status.replaceChildren(renderHealthBadge());

  const themeButtons = (['light', 'dark'] as Theme[]).map((theme) => {
    const b = h('button', { type: 'button', class: 'segment' }, icon(theme === 'light' ? 'sun' : 'moon', 15), h('span', {}, theme === 'light' ? 'Light' : 'Dark'));
    b.addEventListener('click', () => {
      setTheme(theme);
      syncTheme();
    });
    return b;
  });
  const syncTheme = () => themeButtons.forEach((b, i) => b.setAttribute('aria-pressed', String(['light', 'dark'][i] === getTheme())));
  syncTheme();

  const panel = h(
    'div',
    { class: 'settings-panel', id: 'settings-panel', role: 'dialog', 'aria-label': 'Settings', hidden: true },
    account,
    h('p', { class: 'settings-title' }, 'Settings'),
    h('div', { class: 'settings-row' }, h('span', {}, 'Backend'), status),
    h('div', { class: 'settings-row' }, h('span', {}, 'Theme'), h('div', { class: 'segmented', role: 'group', 'aria-label': 'Theme' }, ...themeButtons)),
  );

  const setOpen = (open: boolean) => {
    panel.hidden = !open;
    button.setAttribute('aria-expanded', String(open));
    if (open) checkStatus();
  };
  button.addEventListener('click', () => setOpen(button.getAttribute('aria-expanded') !== 'true'));
  document.addEventListener('click', (event) => {
    if (!panel.hidden && !wrap.contains(event.target as Node)) setOpen(false);
  });
  document.addEventListener('keydown', (event) => {
    if (event.key === 'Escape' && !panel.hidden) {
      setOpen(false);
      button.focus();
    }
  });

  const wrap = h('div', { class: 'sidebar-foot' }, panel, button);
  return wrap;
}
