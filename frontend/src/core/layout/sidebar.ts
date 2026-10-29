import { h } from '../dom';
import { icon, type IconName } from './icons';
import { renderSettings } from './settings';

export interface NavItem {
  path: string;
  label: string;
  icon: IconName;
}

export interface NavGroup {
  title: string;
  items: NavItem[];
}

const KEY = 'logistics_sidebar_collapsed';

export function isSidebarCollapsed(): boolean {
  try {
    return localStorage.getItem(KEY) === '1';
  } catch {
    return false;
  }
}

export function saveSidebarCollapsed(collapsed: boolean): void {
  try {
    localStorage.setItem(KEY, collapsed ? '1' : '0');
  } catch {
    // Private mode: the choice lasts for this page only.
  }
}

interface SidebarOptions {
  collapsed: boolean;
  onToggle: () => boolean; // returns the new collapsed state
}

/**
 * The whole app shell chrome: brand + collapse button (fixed at the top), grouped navigation
 * (scrolls on its own) and Settings (fixed at the bottom). Collapsed mode shows icons only.
 */
export function renderSidebar(groups: NavGroup[], { collapsed, onToggle }: SidebarOptions) {
  const links = new Map<string, HTMLAnchorElement>();

  const collapseButton = h('button', { type: 'button', class: 'icon-btn sidebar-toggle' });
  const syncCollapse = (isCollapsed: boolean) => {
    const label = isCollapsed ? 'Expand sidebar' : 'Collapse sidebar';
    collapseButton.replaceChildren(icon(isCollapsed ? 'panelOpen' : 'panelClose', 20));
    collapseButton.setAttribute('aria-label', label);
    collapseButton.title = label;
    collapseButton.setAttribute('aria-expanded', String(!isCollapsed));
  };
  collapseButton.addEventListener('click', () => syncCollapse(onToggle()));
  syncCollapse(collapsed);

  const head = h('div', { class: 'sidebar-head' }, h('a', { class: 'brand', href: '#/' }, 'Scaleezy ', h('span', {}, 'Logistics')), collapseButton);

  const nav = h(
    'nav',
    { class: 'sidebar-nav', 'aria-label': 'Sections' },
    ...groups.map((group) =>
      h(
        'div',
        { class: 'nav-group' },
        h('p', { class: 'nav-group-title' }, group.title),
        ...group.items.map((item) => {
          const link = h('a', { href: `#/${item.path}`, class: 'nav-link', title: item.label }, icon(item.icon), h('span', { class: 'nav-label' }, item.label));
          links.set(item.path, link);
          return link;
        }),
      ),
    ),
  );

  return {
    el: h('aside', { class: 'sidebar' }, head, nav, renderSettings()),
    setActive(path: string) {
      links.forEach((link, p) => link.toggleAttribute('aria-current', p === path));
      links.get(path)?.scrollIntoView({ block: 'nearest', inline: 'nearest' });
    },
  };
}
