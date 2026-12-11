import { ApiError } from './http';
import { append, h, type Child } from './dom';
import { icon, type IconName } from './layout/icons';

export const dash = (value: unknown): string =>
  value === null || value === undefined || value === '' ? '—' : String(value);

export const formatDate = (iso: string | null | undefined): string =>
  iso ? new Date(iso).toLocaleString('en-IN', { day: 'numeric', month: 'short', year: 'numeric', hour: 'numeric', minute: '2-digit' }) : '—';

export const rupees = (value: number | null | undefined): string =>
  value === null || value === undefined ? '—' : `${value < 0 ? '−' : ''}₹${Math.abs(value).toLocaleString('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 })}`;

export function page(title: string, ...children: Child[]): HTMLElement {
  return h('div', { class: 'page' }, h('header', { class: 'page-header' }, h('h1', {}, title)), ...children);
}

// A card; `actions` (buttons, a count, …) sit on the right of the title.
export function card(title: string, ...children: Child[]): HTMLElement {
  return panel(title, [], ...children);
}

export function panel(title: string, actions: Child[], ...children: Child[]): HTMLElement {
  const header = h('div', { class: 'card-header' }, h('h2', {}, title), actions.length ? h('div', { class: 'row-actions' }, ...actions) : null);
  return h('section', { class: 'card' }, header, ...children);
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
  wrap?: boolean; // long text (items, address); other cells stay on one line
}

export function table<T>(columns: Column<T>[], rows: T[], emptyText = 'Nothing to show'): HTMLElement {
  if (rows.length === 0) return h('p', { class: 'empty' }, emptyText);
  // On a phone every line is a card: the first cell is its title, the others carry their own label.
  const cell = (c: Column<T>, row: T) => {
    const value = c.value(row);
    const none = value === null || value === undefined || value === false || value === '—' || value === '';
    return h('td', { ...align(c), 'data-label': c.label || null, 'data-none': none }, value);
  };
  const align = (c: Column<T>) => ({ class: [c.align ? 'num' : '', c.wrap ? 'wrap' : ''].join(' ').trim() || null });
  return h(
    'div',
    { class: 'table-wrap' },
    h(
      'table',
      {},
      h('thead', {}, h('tr', {}, ...columns.map((c) => h('th', align(c), c.label)))),
      h('tbody', {}, ...rows.map((row) => h('tr', {}, ...columns.map((c) => cell(c, row))))),
    ),
  );
}

export function badge(text: string, kind: 'ok' | 'off' | 'warn' | 'neutral' = 'neutral'): HTMLElement {
  return h('span', { class: `badge badge-${kind}` }, text);
}

// ---------- Buttons ----------

type Variant = 'primary' | 'secondary' | 'ghost' | 'danger';

interface ButtonOptions {
  icon?: IconName;
  variant?: Variant;
  type?: 'button' | 'submit';
  small?: boolean;
  disabled?: boolean;
  onClick?: (button: HTMLButtonElement) => void;
}

const variantClass = (variant: Variant) => (variant === 'primary' ? '' : ` btn-${variant}`);

export function button(label: string, { icon: name, variant = 'primary', type = 'button', small, disabled, onClick }: ButtonOptions = {}): HTMLButtonElement {
  const el = h('button', { type, class: `btn${variantClass(variant)}${small ? ' btn-sm' : ''}`, disabled }, name ? icon(name, small ? 15 : 16) : null, h('span', {}, label));
  if (onClick) el.addEventListener('click', () => onClick(el));
  return el;
}

// Icon-only button; the label is the tooltip and the screen-reader name.
export function iconButton(name: IconName, label: string, { variant = 'ghost', type = 'button', disabled, onClick }: Omit<ButtonOptions, 'icon' | 'small'> = {}): HTMLButtonElement {
  const el = h('button', { type, class: `btn btn-icon${variantClass(variant)}`, title: label, 'aria-label': label, disabled }, icon(name, 16));
  if (onClick) el.addEventListener('click', () => onClick(el));
  return el;
}

// Row actions in tables: view (eye), edit (pencil), cancel (ban).
export const viewButton = (onClick: () => void) => iconButton('eye', 'View', { onClick });
export const editButton = (onClick: (b: HTMLButtonElement) => void) => iconButton('pencil', 'Edit', { variant: 'secondary', onClick });

// Search input with an icon; Enter (or clearing it) runs `onSearch`.
export function searchBox(placeholder: string, onSearch: (text: string) => Promise<void> | void): HTMLFormElement {
  const input = h('input', { type: 'search', name: 'search', placeholder, 'aria-label': placeholder });
  const form = h('form', { class: 'search', role: 'search' }, icon('search', 16), input);
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    void onSearch(input.value.trim());
  });
  input.addEventListener('search', () => input.value === '' && void onSearch('')); // the native ✕
  return form;
}

// ---------- Tabs ----------

export interface TabItem {
  label: string;
  render: () => Child;
}

// Underlined tabs; each panel is built the first time its tab opens and kept after that.
export function tabs(items: TabItem[], start = 0): HTMLElement {
  const panels = items.map(() => h('div', { class: 'tab-panel', role: 'tabpanel', hidden: true }));
  const built = new Set<number>();
  const buttons = items.map((item, i) => {
    const b = h('button', { type: 'button', class: 'tab-link', role: 'tab' }, item.label);
    b.addEventListener('click', () => select(i));
    return b;
  });
  const select = (index: number) => {
    if (!built.has(index)) {
      append(panels[index], items[index].render());
      built.add(index);
    }
    buttons.forEach((b, i) => b.setAttribute('aria-selected', String(i === index)));
    panels.forEach((p, i) => (p.hidden = i !== index));
  };
  select(start);
  return h('div', { class: 'tabs-block' }, h('div', { class: 'tab-list', role: 'tablist' }, ...buttons), ...panels);
}

// ---------- States ----------

export function errorText(error: unknown): string {
  if (error instanceof ApiError) return error.status ? `${error.message} (HTTP ${error.status})` : error.message;
  return error instanceof Error ? error.message : String(error);
}

// "items.0.hsn_code" -> "Item 1 › HSN code"
const humanField = (loc: (string | number)[]) =>
  loc
    .filter((part) => part !== 'body' && part !== 'query' && part !== 'path')
    .map((part, i, all) => {
      if (typeof part === 'number' || /^\d+$/.test(String(part))) return null;
      const next = all[i + 1];
      const words = String(part).replace(/_/g, ' ').replace(/\bhsn\b/i, 'HSN').replace(/\bpincode\b/i, 'PIN code').replace(/\bid\b/i, 'ID');
      const label = words.charAt(0).toUpperCase() + words.slice(1);
      // A list index right after: "items" + 0 -> "Item 1"
      return next !== undefined && /^\d+$/.test(String(next)) ? `${label.replace(/s$/, '')} ${Number(next) + 1}` : label;
    })
    .filter(Boolean)
    .join(' › ');

// Pydantic's wording -> plain words, using the field name for patterns ("^\d{10}$" means nothing to a merchant).
function friendlyMessage(msg: string, loc: (string | number)[]): string {
  const field = String(loc[loc.length - 1] ?? '').toLowerCase();
  const text = msg.replace(/^Value error, /, '');
  if (/^String should match pattern/.test(text)) {
    if (field.includes('phone') || field === 'mobile') return 'must be a 10-digit mobile number';
    if (field.includes('pincode') || field.includes('postcode') || field === 'pin_code' || field === 'pin') return 'must be a 6-digit PIN code';
    if (field.includes('email')) return 'is not a valid email address';
    if (field.includes('awb')) return 'is not a valid AWB number';
    return 'has an invalid format';
  }
  if (text === 'Field required') return 'is required';
  if (/^String should have at least 1 character/.test(text)) return 'is required';
  return text.replace(/^Input should be /, 'should be ').replace(/^String should have /, 'should have ');
}

/** A readable title, the message line(s) and what to do next, for any API / network error. */
export function describeError(error: unknown): { title: string; lines: string[]; hint: string | null } {
  if (!(error instanceof ApiError)) return { title: 'Something went wrong', lines: [errorText(error)], hint: null };
  const { status, detail } = error;
  const lines = Array.isArray(detail)
    ? (detail as { loc?: (string | number)[]; msg: string }[]).map(({ loc = [], msg }) => {
        const where = humanField(loc);
        const text = friendlyMessage(msg, loc);
        // A model-level rule has no field: its message is already a full sentence.
        return where ? `${where} ${text}` : text.charAt(0).toUpperCase() + text.slice(1);
      })
    : [error.message];
  if (status === 0) return { title: 'No connection to the server', lines: ['Check the internet and try again.'], hint: null };
  if (status === 422) return { title: 'Please correct these details', lines, hint: null };
  if (status === 401) return { title: 'Please sign in', lines, hint: null };
  if (status === 403) return { title: 'Not allowed', lines, hint: null };
  if (status === 429) return { title: 'Too many at once', lines, hint: null };
  if (status === 400 || status === 404 || status === 409) return { title: 'The request was not accepted', lines, hint: 'Check the details and try again.' };
  if (status === 502 || status === 503 || status === 504) return { title: 'Delivery partner problem', lines, hint: 'The partner did not respond or refused. Try again in a minute.' };
  console.error(error);
  return { title: 'That did not go through', lines: ['Try again in a minute.'], hint: null };
}

export function errorBox(error: unknown, title?: string): HTMLElement {
  const info = describeError(error);
  return h(
    'div',
    { class: 'alert alert-error alert-block', role: 'alert' },
    h('strong', {}, title ?? info.title),
    info.lines.length > 1 ? h('ul', {}, ...info.lines.map((line) => h('li', {}, line))) : h('p', {}, info.lines[0]),
    info.hint ? h('p', { class: 'alert-hint' }, info.hint) : null,
  );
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
    loading: (text = 'Loading…') => show(h('p', { class: 'empty' }, text)),
    error: (error: unknown, title?: string) => show(errorBox(error, title)),
  };
}

// Disables the button while the task runs so requests are not sent twice.
export async function withBusy(target: HTMLButtonElement, task: () => Promise<void>): Promise<void> {
  const content = [...target.childNodes];
  const iconOnly = target.classList.contains('btn-icon');
  target.disabled = true;
  target.classList.add('is-busy');
  if (!iconOnly) target.replaceChildren('Working…');
  try {
    await task();
  } finally {
    target.disabled = false;
    target.classList.remove('is-busy');
    if (!iconOnly) target.replaceChildren(...content);
  }
}

// Native <dialog> popup; `render` receives `close`. Removed from the page when closed (✕ button, close() or Esc).
export function openModal(title: string, render: (close: () => void) => HTMLElement, size: 'sm' | 'md' | 'lg' = 'lg', onClose?: () => void): void {
  const closeButton = iconButton('x', 'Close');
  const dialog = h('dialog', { class: `modal modal-${size}` });
  let told = false;
  const gone = () => {
    const toast = dialog.querySelector('.toast'); // a message outlives the popup it was said in
    if (toast) document.body.append(toast);
    dialog.remove();
    if (!told) onClose?.();
    told = true;
  };
  const close = () => {
    if (dialog.open) dialog.close();
    gone(); // don't rely only on the async 'close' event
  };
  dialog.append(h('header', { class: 'modal-header' }, h('h2', {}, title), closeButton), h('div', { class: 'modal-body' }, render(close)));
  closeButton.addEventListener('click', close);
  dialog.addEventListener('close', gone);
  dialog.addEventListener('pointerdown', (e) => e.target === dialog && close()); // outside the card
  document.body.append(dialog);
  dialog.showModal();
}
