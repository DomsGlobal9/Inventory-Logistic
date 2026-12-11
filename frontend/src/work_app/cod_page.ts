// Cash the couriers collect at the door: it belongs to the client. What has reached us is paid out from here.
import { h } from '../core/dom';
import { badge, button, openModal } from '../core/components';
import { choice, openForm, paise, row, rows, when } from '../core/ui';
import { live, ownerOnly, walletKind, walletName } from './shared';
import { codEntries, importCod, listCod, payOut } from './api';
import type { CodRow } from './types';

const LINES: Record<string, string> = { EXPECTED: 'To be collected', NO_LONGER: 'Not collected any more', RECEIVED: 'Reached our bank', CLAIM: 'Paid for a lost parcel', PAID_OUT: 'Paid to the client', SET_OFF: 'Used for its wallet debt' };

function openPay(c: CodRow, done: () => void): void {
  const debt = c.set_off_agreed ? Math.min(Math.max(-c.wallet_balance_paise, 0), c.to_pay_paise) : 0;
  openForm({
    title: `Pay ${walletName(c)}`,
    intro: `${paise(c.to_pay_paise)} of their cash has reached us.${c.wallet_balance_paise < 0 ? ` Their wallet owes ${paise(-c.wallet_balance_paise)}${c.set_off_agreed ? ', and they agreed it may be taken from this.' : '.'}` : ''}`,
    fields: [
      { name: 'amount', label: 'Sent to their bank', kind: 'money', value: String((c.to_pay_paise - debt) / 100) },
      ...(debt ? [{ name: 'debt', label: 'Used for their wallet debt', kind: 'money' as const, value: String(debt / 100) }] : []),
      { name: 'ref', label: 'Number of the bank transfer', hint: 'Make the transfer first. The same number is never used twice.' },
    ],
    submit: 'Save the payment',
    save: async (v, m) => {
      await payOut(c.wallet_id, m.amount, m.debt ?? 0, v.ref);
      return 'Saved.';
    },
  }, done);
}

function openCod(c: CodRow, done: () => void): void {
  openModal(walletName(c), (close) => h('div', { class: 'stack' },
    h('div', { class: 'figures' }, ...([['To pay them', c.to_pay_paise], ['Still at the couriers', c.expected_paise], ['Paid so far', c.paid_out_paise + c.set_off_paise]] as [string, number][]).map(([l, n]) => h('div', {}, h('div', { class: 'muted' }, l), h('div', { class: 'big' }, paise(n))))),
    c.to_pay_paise > 0 ? ownerOnly(() => h('div', { class: 'actions' }, button('Pay out', { onClick: () => { close(); openPay(c, done); } }))) : null,
    live(async () => [rows((await codEntries(c.wallet_id)).map((e) => row({ title: LINES[e.kind] ?? e.kind, sub: [when(e.created_at), e.bank_ref ?? e.ref_name ?? e.ref_id, e.note].filter(Boolean).join('. '), side: paise(Math.abs(e.amount_paise)) })), 'Nothing yet.')]).el), 'md');
}

export function renderCodPage(): HTMLElement {
  let show = 'pay';
  const view = live(async () => {
    const all = (await listCod()).filter((c) => c.expected_paise || c.received_paise || c.claims_paise || c.to_pay_paise);
    const seen = all.filter((c) => show === 'all' || c.to_pay_paise > 0).sort((a, b) => b.to_pay_paise - a.to_pay_paise);
    const sum = (k: 'to_pay_paise' | 'expected_paise') => all.reduce((s, c) => s + Math.max(c[k], 0), 0);
    return [
      h('div', { class: 'card' }, h('div', { class: 'figures' }, h('div', {}, h('div', { class: 'muted' }, 'To pay out now'), h('div', { class: 'big' }, paise(sum('to_pay_paise')))), h('div', {}, h('div', { class: 'muted' }, 'Still at the couriers'), h('div', { class: 'big' }, paise(sum('expected_paise')))))),
      rows(seen.map((c) => row({ title: walletName(c), sub: `${walletKind(c)}. ${paise(c.expected_paise)} still at the couriers`, side: paise(c.to_pay_paise), sideSub: c.wallet_balance_paise < 0 ? badge('Wallet owes', 'warn') : null, onOpen: () => openCod(c, () => void view.reload()) })), show === 'pay' ? 'Nobody is waiting for cash.' : 'No cash on delivery yet.'),
    ];
  });
  const bring = () => {
    const yesterday = new Date(Date.now() - 86_400_000);
    openForm({
      title: 'iThink paid us',
      intro: "Choose the day iThink paid out, once the money is in our bank. Each parcel's cash is then written to its client.",
      fields: [{ name: 'day', label: 'Day', kind: 'date', value: `${yesterday.getFullYear()}-${String(yesterday.getMonth() + 1).padStart(2, '0')}-${String(yesterday.getDate()).padStart(2, '0')}` }],
      submit: 'Read it from iThink',
      save: async (v) => {
        const r = await importCod(v.day);
        return r.paid ? `${r.recorded} new of ${r.paid} parcels.${r.unknown.length ? ` ${r.unknown.length} are not ours.` : ''}` : 'iThink paid nothing that day.';
      },
    }, () => void view.reload());
  };
  const filter = choice([{ value: 'pay', label: 'To pay' }, { value: 'all', label: 'All' }], show, 'Show', (v) => { show = v; void view.reload(); });
  return h('div', { class: 'page' }, h('header', { class: 'page-header' }, h('h1', {}, 'COD cash'), ownerOnly(() => button('iThink paid us', { variant: 'secondary', onClick: bring }))), filter.el, view.el);
}
