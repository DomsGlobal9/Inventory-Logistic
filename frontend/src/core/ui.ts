// Questions, short messages and forms in popups, in one look. Money is typed in rupees and kept in whole paise.
import { h, type Child } from './dom';
import { button, openModal, withBusy } from './components';
import { ApiError } from './http';
import { icon } from './layout/icons';

// ---------- Money ----------

const rupee = new Intl.NumberFormat('en-IN', { minimumFractionDigits: 2, maximumFractionDigits: 2 });
/** 48820 -> "₹488.20"; -4160 -> "−₹41.60" */
export const paise = (value: number | null | undefined): string => (value === null || value === undefined ? '—' : `${value < 0 ? '−' : ''}₹${rupee.format(Math.abs(value) / 100)}`);
export const signedPaise = (value: number): string => (value > 0 ? `+${paise(value)}` : paise(value));

/** "5,000.50" -> 500050, worked out on the digits so no paisa is lost. Null when it is not an amount. */
export function toPaise(text: string): number | null {
  const m = /^([+-])?(\d{1,10})(?:\.(\d{1,2}))?$/.exec(text.replace(/[₹,\s]/g, '').replace('−', '-'));
  return m ? (m[1] === '-' ? -1 : 1) * (Number(m[2]) * 100 + Number((m[3] ?? '').padEnd(2, '0') || 0)) : null;
}

// ---------- Words for what went wrong ----------

/** Our own refusals are sentences a person can act on. Anything else goes to the console, and a plain line to the person. */
export function plain(error: unknown): string {
  if (error instanceof ApiError && (error.status >= 400 && error.status < 500) && typeof error.detail === 'string') return error.message;
  if (error instanceof ApiError && error.status === 422 && Array.isArray(error.detail)) {
    // Our own rule ("Give the tracking number...") is a sentence; the checker's own words are not.
    const ours = (error.detail as { msg?: string }[]).map((d) => /^Value error, (.+)/.exec(d.msg ?? '')?.[1]).find(Boolean);
    if (ours) return `${ours}.`.replace(/\.\.$/, '.');
  }
  console.error(error);
  if (error instanceof ApiError && error.status === 422) return 'Something in the form is not right. Check it and try again.';
  if (error instanceof ApiError && error.status === 0) return 'No connection to the server. Check the internet and try again.';
  if (error instanceof ApiError && error.status === 502 && typeof error.detail === 'string') return error.message;
  return 'That did not go through. Nothing was changed. Try again in a minute.';
}

// ---------- A short message at the foot of the screen ----------

export function toast(text: string, kind: 'ok' | 'off' = 'ok'): void {
  document.querySelector('.toast')?.remove();
  const el = h('div', { class: `toast toast-${kind}`, role: 'status' }, text);
  (document.querySelector('dialog[open]:last-of-type') ?? document.body).append(el);
  setTimeout(() => el.remove(), 5000);
}

// ---------- A question ----------

export function ask(text: string, { yes = 'Yes, go on', detail, danger = false }: { yes?: string; detail?: string; danger?: boolean } = {}): Promise<boolean> {
  // "Cancel it? Works only before pickup." -> the question is the title, the rest is said under it.
  const [, question, rest] = /^(.*?\?)\s+([\s\S]+)$/.exec(text) ?? [null, text, undefined];
  detail ??= rest;
  return new Promise((resolve) => {
    let answer = false;
    openModal(question, (close) => {
      const go = button(yes, { variant: danger ? 'danger' : 'primary', onClick: () => { answer = true; close(); } });
      return h('div', { class: 'stack' }, detail ? h('p', {}, detail) : null, h('div', { class: 'modal-actions' }, go, button('Cancel', { variant: 'secondary', onClick: close })));
    }, 'sm', () => resolve(answer));
  });
}

// ---------- A form in a popup ----------

interface FieldDef {
  name: string;
  label: string;
  kind?: 'text' | 'money' | 'number' | 'date' | 'choice' | 'list';
  value?: string;
  hint?: string;
  optional?: boolean;
  options?: { value: string; label: string; hint?: string }[]; // choice: two or three in a row; list: a drop-down
  signed?: boolean; // money that may be taken away: -50
  digits?: number; // exactly so many digits
  min?: string;
}

export type Values = Record<string, string>;

export interface FormDef {
  title: string;
  intro?: Child;
  fields: FieldDef[];
  submit: string;
  danger?: boolean;
  /** Throw to keep the form open with the reason; the text returned is shown once it is done. */
  save: (values: Values, money: Record<string, number>) => Promise<string | void>;
}

export function choice(options: { value: string; label: string; hint?: string }[], start: string, label: string, onPick?: (value: string) => void): { el: HTMLElement; value: () => string } {
  let value = start;
  const hint = h('small', { class: 'muted' });
  const buttons = options.map((o) => h('button', { type: 'button', class: 'segment', onclick: () => pick(o.value, true) }, o.label));
  const pick = (v: string, told = false) => {
    value = v;
    buttons.forEach((b, i) => b.setAttribute('aria-pressed', String(options[i].value === v)));
    hint.textContent = options.find((o) => o.value === v)?.hint ?? '';
    if (told) onPick?.(v);
  };
  pick(start);
  return { el: h('div', { class: 'choice' }, h('div', { class: 'segmented', role: 'group', 'aria-label': label }, ...buttons), hint), value: () => value };
}

export function openForm(def: FormDef, onDone: () => void): void {
  openModal(def.title, (close) => {
    const problem = h('p', { class: 'form-problem', role: 'alert', hidden: true });
    const read: Record<string, () => string> = {};
    const rows = def.fields.map((f) => {
      if (f.kind === 'choice') {
        const c = choice(f.options!, f.value ?? f.options![0].value, f.label);
        read[f.name] = c.value;
        return h('div', { class: 'field' }, h('span', {}, f.label), c.el);
      }
      const control = f.kind === 'list'
        ? h('select', { name: f.name }, ...f.options!.map((o) => h('option', { value: o.value, selected: o.value === f.value }, o.label)))
        : h('input', { name: f.name, type: f.kind === 'date' ? 'date' : 'text', value: f.value ?? '', min: f.min, autocomplete: 'off', maxlength: 500, inputmode: f.kind === 'money' && !f.signed ? 'decimal' : f.kind === 'number' ? 'decimal' : null });
      read[f.name] = () => control.value.trim();
      const shown = f.kind === 'money' ? h('div', { class: 'money' }, h('span', {}, '₹'), control) : control;
      return h('label', { class: 'field' }, h('span', {}, f.label, f.optional ? h('small', { class: 'muted' }, ' (optional)') : null), shown, f.hint ? h('small', {}, f.hint) : null);
    });
    const submit = button(def.submit, { type: 'submit', variant: def.danger ? 'danger' : 'primary' });
    const form = h('form', { class: 'stack' }, def.intro ? (typeof def.intro === 'string' ? h('p', { class: 'muted' }, def.intro) : def.intro) : null, ...rows, problem,
      h('div', { class: 'modal-actions' }, submit, button('Cancel', { variant: 'secondary', onClick: close })));
    form.noValidate = true;
    const say = (text: string, name?: string) => {
      problem.textContent = text;
      problem.hidden = false;
      if (name) form.querySelector<HTMLElement>(`[name="${name}"]:not(.native)`)?.focus();
    };
    form.addEventListener('input', () => (problem.hidden = true));
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const values: Values = {};
      const money: Record<string, number> = {};
      for (const f of def.fields) {
        const v = (values[f.name] = read[f.name]());
        if (!v) {
          if (f.optional) continue;
          return say(`${f.kind === 'list' || f.kind === 'date' ? 'Choose' : 'Fill in'}: ${f.label.toLowerCase()}.`, f.name);
        }
        if (f.kind === 'money') {
          const p = toPaise(v);
          if (p === null || (!f.signed && p < 0)) return say(`${f.label}: type an amount, for example 500 or 488.20.`, f.name);
          money[f.name] = p;
        }
        if (f.kind === 'number' && !/^\d+(\.\d+)?$/.test(v)) return say(`${f.label}: type a number.`, f.name);
        if (f.digits && !new RegExp(`^\\d{${f.digits}}$`).test(v)) return say(`${f.label}: ${f.digits} digits.`, f.name);
      }
      void withBusy(submit, async () => {
        try {
          const done = await def.save(values, money);
          close();
          if (done) toast(done);
          onDone();
        } catch (error) {
          say(plain(error));
        }
      });
    });
    return form;
  }, 'sm');
}

// ---------- Lists as rows ----------

interface RowDef {
  title: Child;
  sub?: Child;
  side?: Child;
  sideSub?: Child;
  actions?: Child[];
  onOpen?: () => void;
  selected?: boolean;
}

const plainTitle = (main: HTMLElement): string => {
  const title = main.querySelector('.row-title')!.cloneNode(true) as HTMLElement;
  title.querySelectorAll('.badge').forEach((b) => b.remove());
  return title.textContent!.trim();
};

const onPhone = () => matchMedia('(max-width: 760px)').matches;

/** One line of a list: what it is, what about it, and at the right an amount, a word, buttons or an arrow. */
export function row(def: RowDef): HTMLElement {
  const main = h('div', { class: 'row-main' }, h('div', { class: 'row-title' }, def.title), def.sub ? h('div', { class: 'muted' }, def.sub) : null);
  const side = def.side || def.sideSub ? h('div', { class: 'row-side' }, def.side ? h('div', { class: 'row-title' }, def.side) : null, def.sideSub ? h('div', { class: 'muted' }, def.sideSub) : null) : null;
  if (!def.onOpen && onPhone() && def.actions?.some(Boolean)) {
    // On a phone the row only says what it is; pressing it brings up the rest with its buttons.
    const open = () => openModal(plainTitle(main), (close) => {
      const buttons = h('div', { class: 'modal-actions' }, ...def.actions!);
      buttons.addEventListener('click', (e) => (e.target as Element).closest('.btn') && close());
      return h('div', { class: 'stack' }, def.sub ? h('p', {}, def.sub instanceof Node ? def.sub.cloneNode(true) : def.sub) : null, buttons);
    }, 'sm');
    return h('button', { type: 'button', class: 'row', onclick: open }, main, side, icon('chevronRight', 16));
  }
  if (def.onOpen) return h('button', { type: 'button', class: 'row', 'aria-current': def.selected ? 'true' : null, onclick: def.onOpen }, main, side);
  return h('div', { class: `row${def.actions?.some(Boolean) ? ' has-actions' : ''}` }, main, side, def.actions?.some(Boolean) ? h('div', { class: 'row-actions' }, ...def.actions) : null);
}

export const rows = (items: HTMLElement[], empty: string): HTMLElement => (items.length ? h('div', { class: 'rows' }, ...items) : h('p', { class: 'empty' }, empty));

export const when = (iso: string | null | undefined): string => {
  if (!iso) return '—';
  const d = new Date(iso);
  const time = d.toLocaleTimeString('en-IN', { hour: 'numeric', minute: '2-digit' });
  const days = Math.round((new Date().setHours(0, 0, 0, 0) - new Date(d).setHours(0, 0, 0, 0)) / 86_400_000);
  return days === 0 ? `Today, ${time}` : days === 1 ? `Yesterday, ${time}` : `${d.toLocaleDateString('en-IN', { day: 'numeric', month: 'short', year: d.getFullYear() === new Date().getFullYear() ? undefined : 'numeric' })}, ${time}`;
};
