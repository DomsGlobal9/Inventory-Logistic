// Our own drop-downs, dates and suggestions. A page writes a plain <select>, <input type="date"> or <input list>;
// whatever appears on the page is dressed here, once. The plain control stays (unseen) and keeps the value.
import { h } from './dom';
import { icon } from './layout/icons';
import { closePopover, isOpenFor, openPopover } from './popover';

const DONE = 'dressed';

/** Runs `then` when code (not the person) sets the value, which fires no event. */
function watchValue(el: HTMLSelectElement | HTMLInputElement, then: () => void): void {
  const proto = Object.getPrototypeOf(el) as object;
  const native = Object.getOwnPropertyDescriptor(proto, 'value')!;
  Object.defineProperty(el, 'value', {
    configurable: true,
    get: () => native.get!.call(el) as string,
    set: (v: string) => {
      native.set!.call(el, v);
      then();
    },
  });
}

function choose(el: HTMLSelectElement | HTMLInputElement, value: string, opener: HTMLElement): void {
  el.value = value;
  closePopover();
  opener.focus();
  el.dispatchEvent(new Event('input', { bubbles: true }));
  el.dispatchEvent(new Event('change', { bubbles: true }));
}

function opener(name: 'chevronDown' | 'calendar', el: HTMLElement): { button: HTMLButtonElement; text: HTMLElement } {
  const text = h('span', { class: 'pick-text' });
  const button = h('button', { type: 'button', class: 'pick', 'aria-haspopup': 'listbox', 'aria-label': el.getAttribute('aria-label') }, text, icon(name, 16));
  el.classList.add('native');
  el.tabIndex = -1;
  el.setAttribute('aria-hidden', 'true');
  el.before(button);
  return { button, text };
}

/** Arrow keys, Home and End walk the options; Enter picks (they are buttons). */
function walkable(list: HTMLElement, start: HTMLElement | null): void {
  list.addEventListener('keydown', (e) => {
    const all = [...list.querySelectorAll<HTMLButtonElement>('button:not(:disabled)')];
    const at = all.indexOf(document.activeElement as HTMLButtonElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: all.length - 1 }[e.key];
    if (to === undefined) return;
    e.preventDefault();
    all[Math.max(0, Math.min(to, all.length - 1))]?.focus();
  });
  start?.focus();
  start?.scrollIntoView({ block: 'nearest' });
}

function dressSelect(select: HTMLSelectElement): void {
  const { button, text } = opener('chevronDown', select);
  const sync = () => {
    const chosen = select.selectedOptions[0];
    text.textContent = chosen?.textContent || 'Choose';
    text.classList.toggle('is-empty', !chosen?.value);
    button.disabled = select.disabled;
  };
  button.addEventListener('click', () => {
    if (isOpenFor(button)) return closePopover();
    const options = [...select.options].map((o) =>
      h('button', { type: 'button', role: 'option', class: 'option', 'aria-selected': String(o.selected), disabled: o.disabled, onclick: () => choose(select, o.value, button) }, h('span', {}, o.textContent || 'None'), o.selected ? icon('check', 15) : null),
    );
    const list = h('div', { class: 'options', role: 'listbox' }, ...options);
    if (options.length > 12) {
      const find = h('input', { type: 'text', placeholder: 'Type to find', 'aria-label': 'Type to find', autocomplete: 'off' });
      find.addEventListener('input', () => options.forEach((o) => (o.hidden = !o.textContent!.toLowerCase().includes(find.value.trim().toLowerCase()))));
      list.prepend(h('div', { class: 'options-find' }, find));
      openPopover(button, list);
      walkable(list, find);
    } else {
      openPopover(button, list);
      walkable(list, options.find((o) => o.getAttribute('aria-selected') === 'true') ?? options[0] ?? null);
    }
  });
  watchValue(select, sync);
  select.addEventListener('change', sync);
  select.form?.addEventListener('reset', () => setTimeout(sync));
  new MutationObserver(sync).observe(select, { childList: true, subtree: true, attributes: true, attributeFilter: ['disabled', 'selected'] });
  sync();
}

const iso = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
const parse = (v: string) => (/^\d{4}-\d{2}-\d{2}$/.test(v) ? new Date(`${v}T00:00:00`) : null);
export const dayText = (v: string | Date) => (typeof v === 'string' ? parse(v) ?? new Date(v) : v).toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: 'numeric' });

function dressDate(input: HTMLInputElement): void {
  const { button, text } = opener('calendar', input);
  const sync = () => {
    text.textContent = input.value ? dayText(input.value) : 'Choose a day';
    text.classList.toggle('is-empty', !input.value);
    button.disabled = input.disabled;
  };
  button.addEventListener('click', () => {
    if (isOpenFor(button)) return closePopover();
    let month = parse(input.value) ?? new Date();
    const panel = h('div', { class: 'calendar', role: 'dialog', 'aria-label': 'Choose a day' });
    const draw = (focus?: string) => {
      const first = new Date(month.getFullYear(), month.getMonth(), 1);
      const days = new Date(month.getFullYear(), month.getMonth() + 1, 0).getDate();
      const lead = (first.getDay() + 6) % 7; // Monday first
      const go = (n: number) => { month = new Date(month.getFullYear(), month.getMonth() + n, 1); draw(); };
      panel.replaceChildren(
        h('div', { class: 'calendar-head' },
          h('button', { type: 'button', class: 'btn btn-icon btn-ghost', 'aria-label': 'Month before', onclick: () => go(-1) }, icon('chevronLeft', 16)),
          h('strong', {}, month.toLocaleDateString('en-IN', { month: 'long', year: 'numeric' })),
          h('button', { type: 'button', class: 'btn btn-icon btn-ghost', 'aria-label': 'Month after', onclick: () => go(1) }, icon('chevronRight', 16))),
        h('div', { class: 'calendar-days' },
          ...['Mo', 'Tu', 'We', 'Th', 'Fr', 'Sa', 'Su'].map((d) => h('span', { class: 'muted' }, d)),
          ...Array.from({ length: lead }, () => h('span', {})),
          ...Array.from({ length: days }, (_, i) => {
            const value = iso(new Date(month.getFullYear(), month.getMonth(), i + 1));
            return h('button', { type: 'button', class: `day${value === iso(new Date()) ? ' is-today' : ''}`, 'aria-label': dayText(value), 'aria-pressed': String(value === input.value),
              disabled: (!!input.min && value < input.min) || (!!input.max && value > input.max), onclick: () => choose(input, value, button) }, i + 1);
          })),
      );
      if (focus) panel.querySelector<HTMLElement>(`[aria-label="${dayText(focus)}"]`)?.focus();
    };
    draw();
    openPopover(button, panel);
    draw(input.value || iso(new Date()));
  });
  watchValue(input, sync);
  input.addEventListener('change', sync);
  input.form?.addEventListener('reset', () => setTimeout(sync));
  sync();
}

function dressSuggestions(input: HTMLInputElement): void {
  const source = input.list as HTMLDataListElement | null;
  if (!source) return;
  input.removeAttribute('list');
  input.setAttribute('autocomplete', 'off');
  const show = () => {
    const typed = input.value.trim().toLowerCase();
    const found = [...source.options].filter((o) => `${o.value} ${o.textContent}`.toLowerCase().includes(typed) && o.value !== input.value).slice(0, 8);
    if (!found.length) return isOpenFor(input) ? closePopover() : undefined;
    openPopover(input, h('div', { class: 'options' }, ...found.map((o) =>
      h('button', { type: 'button', class: 'option', onclick: () => { choose(input, o.value, input); closePopover(); } }, h('span', {}, o.value, o.textContent ? h('small', { class: 'muted' }, ` ${o.textContent}`) : null)))));
  };
  input.addEventListener('input', (e) => e.isTrusted && show());
  input.addEventListener('click', show);
}

function dress(root: ParentNode | Element): void {
  const pick = <T extends Element>(q: string) => [...(root instanceof Element && root.matches(q) ? [root] : []), ...root.querySelectorAll(q)] as unknown as T[];
  const once = <T extends HTMLElement>(q: string, fn: (el: T) => void) =>
    pick<T>(q).forEach((el) => {
      if (el.dataset[DONE]) return;
      el.dataset[DONE] = '1';
      fn(el);
    });
  once<HTMLSelectElement>('select', dressSelect);
  once<HTMLInputElement>('input[type="date"]', dressDate);
  once<HTMLInputElement>('input[list]', dressSuggestions);
}

export function dressControls(): void {
  dress(document.body);
  new MutationObserver((changes) => changes.forEach((c) => c.addedNodes.forEach((n) => n instanceof Element && dress(n)))).observe(document.body, { childList: true, subtree: true });
}
