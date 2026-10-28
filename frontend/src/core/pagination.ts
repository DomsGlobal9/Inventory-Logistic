import { h } from './dom';

export interface Pagination {
  total: number;
  count: number;
  per_page: number;
  current_page: number;
  total_pages: number;
  has_next?: boolean;
  total_known?: boolean; // false when Shiprocket only says "there is a next page"
}

// "Page 1 of 3 · 45 item(s)  ← Prev  Next →" (or "Page 1" when the total is unknown); nothing for an empty list.
export function pager(p: Pagination, onPage: (page: number) => void, noun = 'item'): HTMLElement | null {
  if (p.total <= 0 && p.count <= 0) return null;
  const hasNext = p.has_next ?? p.current_page < p.total_pages;
  const prev = h('button', { type: 'button', class: 'btn btn-ghost', disabled: p.current_page <= 1 }, '← Prev');
  const next = h('button', { type: 'button', class: 'btn btn-ghost', disabled: !hasNext }, 'Next →');
  prev.addEventListener('click', () => onPage(p.current_page - 1));
  next.addEventListener('click', () => onPage(p.current_page + 1));
  const label = p.total_known === false ? `Page ${p.current_page}` : `Page ${p.current_page} of ${p.total_pages} · ${p.total} ${noun}(s)`;
  return h('div', { class: 'actions pager' }, h('span', { class: 'muted' }, label), prev, next);
}
