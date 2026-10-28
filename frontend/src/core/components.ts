import { ApiError } from './http';
import { append, h, type Child } from './dom';

export const dash = (value: unknown): string =>
  value === null || value === undefined || value === '' ? '—' : String(value);

export const formatDate = (iso: string | null | undefined): string =>
  iso ? new Date(iso).toLocaleString() : '—';

export function page(title: string, subtitle: string, ...children: Child[]): HTMLElement {
  return h('div', { class: 'page' }, h('header', { class: 'page-header' }, h('h1', {}, title), h('p', {}, subtitle)), ...children);
}

export function card(title: string, ...children: Child[]): HTMLElement {
  return h('section', { class: 'card' }, h('h2', {}, title), ...children);
}

export function field(label: string, control: HTMLElement, hint?: string): HTMLElement {
  return h('label', { class: 'field' }, h('span', {}, label), control, hint ? h('small', {}, hint) : null);
}

export function alertBox(kind: 'error' | 'info' | 'success' | 'warning', text: string): HTMLElement {
  return h('div', { class: `alert alert-${kind}`, role: kind === 'error' ? 'alert' : 'status' }, text);
}

export function keyValues(pairs: [string, Child][]): HTMLElement {
  const list = h('dl', { class: 'kv' });
  for (const [key, value] of pairs) append(list, h('dt', {}, key), h('dd', {}, value ?? '—'));
  return list;
}

export interface Column<T> {
  label: string;
  value: (row: T) => Child;
  align?: 'right';
}

export function table<T>(columns: Column<T>[], rows: T[], emptyText = 'Nothing to show'): HTMLElement {
  if (rows.length === 0) return h('p', { class: 'muted' }, emptyText);
  const align = (c: Column<T>) => (c.align ? { class: 'num' } : {});
  return h(
    'div',
    { class: 'table-wrap' },
    h(
      'table',
      {},
      h('thead', {}, h('tr', {}, ...columns.map((c) => h('th', align(c), c.label)))),
      h('tbody', {}, ...rows.map((row) => h('tr', {}, ...columns.map((c) => h('td', align(c), c.value(row)))))),
    ),
  );
}

export function badge(text: string, kind: 'ok' | 'off' | 'neutral' = 'neutral'): HTMLElement {
  return h('span', { class: `badge badge-${kind}` }, text);
}

export function errorText(error: unknown): string {
  if (error instanceof ApiError) return error.status ? `${error.message} (HTTP ${error.status})` : error.message;
  return error instanceof Error ? error.message : String(error);
}

// A container that shows loading / error / result states for one API call.
export function resultArea() {
  const el = h('div', { class: 'result', 'aria-live': 'polite' });
  const show = (...children: Child[]) => {
    el.replaceChildren();
    append(el, ...children);
  };
  return {
    el,
    show,
    loading: (text = 'Loading…') => show(h('p', { class: 'muted' }, text)),
    error: (error: unknown) => show(alertBox('error', errorText(error))),
  };
}

// Disables the button while the task runs so requests are not sent twice.
export async function withBusy(button: HTMLButtonElement, task: () => Promise<void>): Promise<void> {
  const label = button.textContent;
  button.disabled = true;
  button.textContent = 'Working…';
  try {
    await task();
  } finally {
    button.disabled = false;
    button.textContent = label;
  }
}

// Native <dialog> popup; `render` receives `close`. Removed from the page when closed (✕ button, close() or Esc).
export function openModal(title: string, render: (close: () => void) => HTMLElement): void {
  const closeButton = h('button', { type: 'button', class: 'btn btn-ghost', 'aria-label': 'Close' }, '✕');
  const dialog = h('dialog', { class: 'modal' });
  const close = () => {
    if (dialog.open) dialog.close();
    dialog.remove(); // don't rely only on the async 'close' event
  };
  dialog.append(h('header', { class: 'modal-header' }, h('h2', {}, title), closeButton), render(close));
  closeButton.addEventListener('click', close);
  dialog.addEventListener('close', () => dialog.remove());
  document.body.append(dialog);
  dialog.showModal();
}
