// The frame around every page. Computer: a short menu at the left. Phone: a bar at the bottom with the three things
// used all day, and the rest under More.
import { h } from '../dom';
import { icon, type IconName } from './icons';
import { openPopover, closePopover, isOpenFor } from '../popover';
import { openModal } from '../components';
import { choice } from '../ui';
import { session } from '../session';
import { getTheme, setTheme, type Theme } from '../theme';
import { signOut } from '../../staff_app/api';
import { openPasswordChange } from '../../staff_app/password_form';

export interface Section {
  id: string;
  label: string;
  icon: IconName;
  path: string; // where the menu leads
}

const ON_THE_BAR = 3; // on a phone; then More

async function leave(): Promise<void> {
  await signOut().catch(() => undefined); // the server may be away: this browser forgets the sign-in anyway
  session.end();
}

const themeChoice = () => choice([{ value: 'light', label: 'Light' }, { value: 'dark', label: 'Dark' }], getTheme(), 'Colours', (v) => setTheme(v as Theme)).el;

function accountMenu(done: () => void): HTMLElement[] {
  const person = session.person();
  return [
    person ? h('div', { class: 'account-who' }, h('strong', {}, person.name), h('div', { class: 'muted' }, person.email)) : h('div', { class: 'account-who muted' }, 'No sign-in on this server'),
    h('div', { class: 'account-theme' }, h('span', {}, 'Colours'), themeChoice()),
    ...(person
      ? [
          h('button', { type: 'button', class: 'option', onclick: () => { done(); openPasswordChange(); } }, h('span', {}, 'Change password')),
          h('button', { type: 'button', class: 'option', onclick: () => void leave() }, h('span', {}, 'Sign out')),
        ]
      : []),
  ];
}

export function renderShell(sections: Section[]) {
  const links = new Map<string, HTMLElement[]>();
  const counts = new Map<string, HTMLElement[]>();
  const remember = (map: Map<string, HTMLElement[]>, id: string, el: HTMLElement) => map.set(id, [...(map.get(id) ?? []), el]);

  const link = (s: Section, cls: string) => {
    const count = h('b', { class: 'count', hidden: true });
    const a = h('a', { href: `#/${s.path}`, class: cls }, icon(s.icon, cls === 'bar-item' ? 22 : 18), h('span', {}, s.label), count);
    remember(links, s.id, a);
    remember(counts, s.id, count);
    return a;
  };

  const who = session.person()?.name ?? 'Account';
  const account = h('button', { type: 'button', class: 'menu-item', 'aria-haspopup': 'menu' }, icon('user', 18), h('span', {}, who), icon('chevronDown', 14));
  account.addEventListener('click', () => (isOpenFor(account) ? closePopover() : openPopover(account, h('div', { class: 'options account' }, ...accountMenu(closePopover)))));

  const menu = h('aside', { class: 'menu' }, h('a', { class: 'brand', href: '#/' }, 'ScaleEzy ', h('span', {}, 'Logistics')), h('nav', { 'aria-label': 'Menu' }, ...sections.map((s) => link(s, 'menu-item'))), h('div', { class: 'menu-foot' }, account));

  const rest = sections.slice(ON_THE_BAR);
  const more = h('button', { type: 'button', class: 'bar-item' }, icon('menu', 22), h('span', {}, 'More'));
  rest.forEach((s) => remember(links, s.id, more));
  more.addEventListener('click', () =>
    openModal('More', (close) => h('div', { class: 'more' },
      ...rest.map((s) => h('a', { href: `#/${s.path}`, class: 'more-item', onclick: close }, icon(s.icon, 20), h('span', {}, s.label), icon('chevronRight', 16))),
      h('div', { class: 'account' }, ...accountMenu(close))), 'sm'));
  const bar = h('nav', { class: 'bar', 'aria-label': 'Menu' }, ...sections.slice(0, ON_THE_BAR).map((s) => link(s, 'bar-item')), more);

  return {
    menu,
    bar,
    setActive(id: string) {
      new Set([...links.values()].flat()).forEach((el) => el.removeAttribute('aria-current'));
      links.get(id)?.forEach((el) => el.setAttribute('aria-current', 'page'));
    },
    setCount(id: string, n: number) {
      counts.get(id)?.forEach((el) => {
        el.textContent = String(n);
        el.hidden = n === 0;
      });
    },
  };
}
