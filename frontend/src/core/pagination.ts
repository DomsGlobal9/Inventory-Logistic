import { h } from './dom';
import { iconButton } from './components';

export interface Pagination {
  total: number;
  count: number;
  per_page: number;
  current_page: number;
  total_pages: number;
  has_next?: boolean;
  total_known?: boolean; // false when Shiprocket only says "there is a next page"
}

// The one pager used on every list: "45 orders · Page 1 of 3  ‹ ›". Nothing for an empty list.
export function pager(p: Pagination, onPage: (page: number) => void, noun = 'item'): HTMLElement | null {
  if (p.total <= 0 && p.count <= 0) return null;
  const hasNext = p.has_next ?? p.current_page < p.total_pages;
  const plural = (n: number) => `${n} ${n === 1 ? noun : noun.endsWith('y') ? `${noun.slice(0, -1)}ies` : `${noun}s`}`;
  const label = p.total_known === false ? `Page ${p.current_page}` : `${plural(p.total)} · Page ${p.current_page} of ${Math.max(p.total_pages, 1)}`;
  return h(
    'div',
    { class: 'pager' },
    h('span', {}, label),
    h(
      'div',
      { class: 'row-actions' },
      iconButton('chevronLeft', 'Previous page', { variant: 'secondary', disabled: p.current_page <= 1, onClick: () => onPage(p.current_page - 1) }),
      iconButton('chevronRight', 'Next page', { variant: 'secondary', disabled: !hasNext, onClick: () => onPage(p.current_page + 1) }),
    ),
  );
}
