// Payments by bank or UPI that a client says it made: look in the bank, then confirm. Online ones need nobody.
import { h } from '../core/dom';
import { badge, button, openModal } from '../core/components';
import { choice, openForm, paise, row, rows, when } from '../core/ui';
import { changed, live, ownerOnly, walletName } from './shared';
import { confirmPayment, listPayments, listWallets, rejectPayment, reversePayment } from './api';
import type { Payment, PaymentState } from './types';

const METHODS = { UPI: 'UPI', BANK: 'Bank transfer', ONLINE: 'Online (Razorpay)' } as const;
const STATES: Record<PaymentState, () => HTMLElement> = {
  PENDING: () => badge('To confirm', 'warn'),
  CONFIRMED: () => badge('In the wallet', 'ok'),
  REJECTED: () => badge('Not received', 'off'),
  REVERSED: () => badge('Taken back', 'off'),
};

export function openConfirm(p: Payment, who: string, done: () => void): void {
  openForm({
    title: `${who} paid ${paise(p.amount_paise)}?`,
    intro: h('div', { class: 'stack' }, h('p', { class: 'muted' }, 'Find it in the bank first. Confirming adds the money at once, and waiting parcels go.'),
      h('dl', { class: 'kv' }, h('dt', {}, 'Number'), h('dd', {}, p.utr), h('dt', {}, 'How'), h('dd', {}, METHODS[p.method]), h('dt', {}, 'Told us'), h('dd', {}, `${when(p.created_at)}, ${p.requested_by}`), ...(p.note ? [h('dt', {}, 'Note'), h('dd', {}, p.note)] : []))),
    fields: [
      { name: 'answer', label: 'In the bank', kind: 'choice', options: [{ value: 'yes', label: 'It is there' }, { value: 'no', label: 'Not received', hint: 'The client can enter it again with the right number.' }] },
      { name: 'amount', label: 'What arrived', kind: 'money', value: String(p.amount_paise / 100) },
    ],
    submit: 'Save',
    save: async (v, m) => {
      if (v.answer === 'no') {
        await rejectPayment(p.id, 'Not found in the bank');
        return 'Saved as not received.';
      }
      await confirmPayment(p.id, m.amount);
      return `${paise(m.amount)} added to ${who}.`;
    },
  }, done);
}

function openPayment(p: Payment, who: string, done: () => void): void {
  openModal(`${paise(p.amount_paise)} from ${who}`, (close) => h('div', { class: 'stack' },
    h('dl', { class: 'kv' }, h('dt', {}, 'State'), h('dd', {}, STATES[p.state]()), h('dt', {}, 'Number'), h('dd', {}, p.utr), h('dt', {}, 'How'), h('dd', {}, METHODS[p.method]),
      h('dt', {}, 'Told us'), h('dd', {}, `${when(p.created_at)}, ${p.requested_by}`), h('dt', {}, 'Decided'), h('dd', {}, p.decided_by ? `${when(p.decided_at)}, ${p.decided_by}` : '—'), h('dt', {}, 'Note'), h('dd', {}, p.note ?? '—')),
    p.state === 'CONFIRMED' ? ownerOnly(() => h('div', { class: 'modal-actions' }, button('The bank took it back', { variant: 'danger', onClick: () => {
      close();
      openForm({
        title: 'Take this payment back?', intro: `${paise(p.amount_paise)} leaves the wallet of ${who}, also when it goes below ₹0. What Razorpay refunded already is not taken twice.`,
        fields: [{ name: 'reason', label: 'Why' }], submit: 'Take it back', danger: true,
        save: async (v) => { await reversePayment(p.id, v.reason); return 'Taken back.'; },
      }, done);
    } }))) : null), 'sm');
}

export function renderPaymentsPage(): HTMLElement {
  let state: PaymentState | '' = 'PENDING';
  const view = live(async () => {
    const [payments, { wallets }] = await Promise.all([listPayments(state || undefined), listWallets()]);
    const name = new Map(wallets.map((w) => [w.wallet_id, walletName(w)]));
    const done = () => { void view.reload(); changed(); };
    return [rows(payments.map((p) => {
      const who = name.get(p.wallet_id) ?? `Wallet ${p.wallet_id}`;
      const pending = p.state === 'PENDING' && ownerOnly(() => true);
      return row({ title: who, sub: `${METHODS[p.method]}, ${p.utr}. ${when(p.created_at)}`, side: paise(p.amount_paise), sideSub: STATES[p.state](), onOpen: () => (pending ? openConfirm(p, who, done) : openPayment(p, who, done)) });
    }), state === 'PENDING' ? 'No payment waits for you.' : 'No payments here.')];
  });
  const filter = choice([{ value: 'PENDING', label: 'To confirm' }, { value: 'CONFIRMED', label: 'Confirmed' }, { value: 'REJECTED', label: 'Not received' }, { value: '', label: 'All' }], state, 'Show', (v) => { state = v as PaymentState; void view.reload(); });
  return h('div', { class: 'stack' }, filter.el, view.el);
}
