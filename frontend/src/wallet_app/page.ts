import { formValues, h } from '../core/dom';
import {
  alertBox, badge, button, dash, errorBox, field, formatDate, page, panel, resultArea, rupees, table, tabs, viewButton, withBusy,
} from '../core/components';
import {
  addAdjustment, checkWallets, getWallet, listRecharges, listTransactions, listWallets, setCharging, startRecharge, syncRecharge,
  verifyRecharge,
} from './api';
import { CheckoutClosed, payWithCheckout } from './checkout';
import { session } from '../core/session';
import type { Recharge, RechargeState, StaffWallet, Transaction, TransactionKind, Wallet } from './types';

// Staff actions are recorded with this name (the console has no sign-in of its own).
const BY = 'Logistics console'; // the server writes who is signed in instead

const KIND_TEXT: Record<TransactionKind, string> = {
  RECHARGE: 'Recharge',
  HOLD: 'Held for booking',
  CAPTURE: 'Booking paid',
  RELEASE: 'Given back',
  REFUND: 'Refunded',
  ADJUSTMENT: 'Adjustment',
};

const signed = (value: number) => (value === 0 ? '—' : `${value > 0 ? '+' : '−'}${rupees(Math.abs(value))}`);
const money = (value: number) => h('span', { class: value < 0 ? 'text-off' : null }, rupees(value));
const charging = (enabled: boolean) => badge(enabled ? 'Charged' : 'Not charged', enabled ? 'ok' : 'neutral');

function rechargeNotice(state: RechargeState): HTMLElement | null {
  if (!state.recharge_enabled) return alertBox('warning', state.recharge_message ?? 'Recharges are off on this server.');
  if (state.recharge_mode === 'test')
    return alertBox('info', 'Razorpay test mode: no real money moves. Pay with Razorpay’s test card 4111 1111 1111 1111 (any future date, any CVV) or the UPI ID success@razorpay.');
  return null;
}

function stat(label: string, value: HTMLElement | string): HTMLElement {
  return h('div', { class: 'stat' }, h('span', { class: 'muted' }, label), h('span', { class: 'stat-value' }, value));
}

// ---------- One boutique's wallet ----------

function transactionsTable(rows: Transaction[]): HTMLElement {
  return table<Transaction>(
    [
      { label: 'When', value: (t) => formatDate(t.created_at) },
      { label: 'What', value: (t) => KIND_TEXT[t.kind] },
      { label: 'Details', value: (t) => [t.note, t.by ? `by ${t.by}` : null].filter(Boolean).join(' · ') || '—', wrap: true },
      { label: 'Available', value: (t) => signed(t.available_change), align: 'right' },
      { label: 'Held', value: (t) => signed(t.held_change), align: 'right' },
      { label: 'Available after', value: (t) => money(t.available_after), align: 'right' },
    ],
    rows,
    'No money has moved yet',
  );
}

/** "₹488.20 added to the wallet (paid ₹500.00, Razorpay fee ₹11.80)". */
function addedText(r: Recharge): string {
  const added = `${rupees(r.credited ?? r.amount)} added to the wallet`;
  return r.fee ? `${added} (paid ${rupees(r.amount)}, Razorpay fee ${rupees(r.fee)}${r.credited === r.amount ? ', paid by ScaleEzy' : ''}).` : `${added}.`;
}

function rechargesTable(rows: Recharge[], onSync: (r: Recharge, b: HTMLButtonElement) => void): HTMLElement {
  const status = (r: Recharge) => badge(r.status === 'PAID' ? 'Paid' : r.status === 'FAILED' ? 'Failed' : 'Waiting', r.status === 'PAID' ? 'ok' : r.status === 'FAILED' ? 'off' : 'neutral');
  return table<Recharge>(
    [
      { label: 'Started', value: (r) => formatDate(r.created_at) },
      { label: 'Paid', value: (r) => rupees(r.amount), align: 'right' },
      { label: 'Razorpay fee', value: (r) => (r.fee === null ? '—' : rupees(r.fee)), align: 'right' },
      { label: 'Added', value: (r) => (r.credited === null ? '—' : rupees(r.credited)), align: 'right' },
      { label: 'Status', value: status },
      { label: 'Credited by', value: (r) => dash(r.credited_via) },
      { label: 'Razorpay', value: (r) => [r.razorpay_payment_id ?? r.razorpay_order_id, r.mode === 'test' ? 'test' : null].filter(Boolean).join(' · ') || '—' },
      { label: 'Note', value: (r) => dash(r.message), wrap: true },
      { label: '', value: (r) => (r.status === 'CREATED' && r.razorpay_order_id ? button('Check', { icon: 'refresh', variant: 'secondary', small: true, onClick: (b) => onSync(r, b) }) : null) },
    ],
    rows,
    'No recharges yet',
  );
}

function walletDetail(row: StaffWallet, onChanged: () => void): HTMLElement {
  const area = resultArea();
  const message = h('div', {});
  const say = (el: HTMLElement | null) => message.replaceChildren(...(el ? [el] : []));

  const render = async () => {
    const [wallet, transactions, recharges] = await Promise.all([getWallet(row.boutique_id), listTransactions(row.boutique_id), listRecharges(row.boutique_id)]);
    area.show(
      h(
        'div',
        { class: 'stack' },
        h('div', { class: 'actions' }, stat('Available', money(wallet.available)), stat('Held for bookings', rupees(wallet.held)), stat('Can spend now', money(wallet.can_spend)), charging(wallet.enabled)),
        message,
        chargingControl(wallet),
        rechargeForm(wallet),
        session.isOwner() ? adjustmentForm() : null,
        tabs([
          { label: `Transactions (${transactions.length})`, render: () => transactionsTable(transactions) },
          { label: `Recharges (${recharges.length})`, render: () => rechargesTable(recharges, sync) },
        ]),
      ),
    );
  };
  const reload = async () => {
    try {
      await render();
      onChanged();
    } catch (error) {
      area.error(error);
    }
  };

  const sync = (recharge: Recharge, b: HTMLButtonElement) =>
    void withBusy(b, async () => {
      try {
        const after = await syncRecharge(row.boutique_id, recharge.id);
        say(after.status === 'PAID' ? alertBox('success', addedText(after)) : alertBox('info', after.message ?? 'Not paid yet.'));
        await reload();
      } catch (error) {
        say(errorBox(error));
      }
    });

  function chargingControl(wallet: Wallet): HTMLElement {
    const toggle = button(wallet.enabled ? 'Stop charging bookings' : 'Charge bookings to this wallet', {
      icon: wallet.enabled ? 'ban' : 'zap',
      variant: wallet.enabled ? 'danger' : 'primary',
      onClick: (b) =>
        void withBusy(b, async () => {
          try {
            await setCharging(row.boutique_id, !wallet.enabled, BY);
            say(alertBox('success', wallet.enabled ? 'Bookings are no longer charged to the wallet.' : 'Bookings are now paid from the wallet.'));
            await reload();
          } catch (error) {
            say(errorBox(error));
          }
        }),
    });
    const hint = wallet.enabled
      ? 'Each booking holds the price the boutique was shown, spends it once booked and gives it back if not booked or cancelled.'
      : 'Off: bookings work as before and nothing is taken from the wallet.';
    return h('div', { class: 'actions' }, session.isOwner() ? toggle : null, h('span', { class: 'muted' }, hint));
  }

  function rechargeForm(wallet: Wallet): HTMLElement {
    const submit = button('Recharge with Razorpay', { icon: 'wallet', type: 'submit', disabled: !wallet.recharge_enabled });
    const form = h(
      'form',
      { class: 'form-row' },
      field('Recharge amount (₹)', h('input', { name: 'amount', type: 'number', min: wallet.min_recharge, step: '0.01', required: true, placeholder: String(Math.max(wallet.min_recharge, 500)), inputmode: 'decimal' }),
        `At least ${rupees(wallet.min_recharge)}. Razorpay takes a fee on every payment; what is added is shown after paying.`),
      submit,
    );
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const amount = Number(formValues(form).amount);
      void withBusy(submit, async () => {
        let started;
        try {
          started = await startRecharge(row.boutique_id, amount, BY);
        } catch (error) {
          say(errorBox(error, 'The recharge could not be started'));
          return;
        }
        try {
          const paid = await payWithCheckout(started.checkout, { name: row.boutique_name });
          const after = await verifyRecharge(row.boutique_id, started.recharge.id, paid);
          say(after.status === 'PAID' ? alertBox('success', addedText(after)) : alertBox('warning', after.message ?? 'Paid, waiting for Razorpay to confirm.'));
          form.reset();
        } catch (error) {
          say(error instanceof CheckoutClosed ? alertBox('info', `${error.message} If you did pay, press Check on the recharge.`) : errorBox(error, 'The recharge was not completed'));
        }
        await reload();
      });
    });
    return h('div', { class: 'stack' }, rechargeNotice(wallet), form);
  }

  function adjustmentForm(): HTMLElement {
    const submit = button('Record adjustment', { icon: 'pencil', variant: 'secondary', type: 'submit' });
    const form = h(
      'form',
      { class: 'form-row' },
      field('Adjustment (₹)', h('input', { name: 'amount', type: 'number', step: '0.01', required: true, placeholder: '-45 or 100' })),
      field('Reason', h('input', { name: 'reason', required: true, minlength: 3, maxlength: 500, placeholder: 'Weight dispute on order B7-21' })),
      submit,
    );
    form.addEventListener('submit', (event) => {
      event.preventDefault();
      const v = formValues(form);
      const amount = Number(v.amount);
      if (!amount) {
        say(alertBox('warning', 'An adjustment cannot be zero.'));
        return;
      }
      void withBusy(submit, async () => {
        try {
          const t = await addAdjustment(row.boutique_id, amount, v.reason, BY);
          say(alertBox('success', `Adjustment of ${signed(t.available_change)} recorded. Available now ${rupees(t.available_after)}.`));
          form.reset();
          await reload();
        } catch (error) {
          say(errorBox(error));
        }
      });
    });
    return h('div', { class: 'stack' }, form, h('p', { class: 'muted' }, 'Adjustment: negative takes money (e.g. a courier’s weight charge), positive adds it. Always recorded with its reason.'));
  }

  area.loading();
  void reload();
  return panel(`${row.boutique_name} · wallet`, [h('span', { class: 'muted' }, row.boutique_id)], area.el);
}

// ---------- Every wallet ----------

export function renderWalletsPage(): HTMLElement {
  const list = resultArea();
  const notice = h('div', {});
  const checkResult = h('div', {});
  const detail = h('div', {});
  let selected: string | null = null;

  const open = (row: StaffWallet) => {
    selected = row.boutique_id;
    detail.replaceChildren(walletDetail(row, () => void load(false)));
    detail.scrollIntoView({ behavior: 'smooth', block: 'start' });
  };

  const load = async (showLoading = true) => {
    if (showLoading) list.loading();
    try {
      const data = await listWallets();
      notice.replaceChildren(...[rechargeNotice(data)].filter((el): el is HTMLElement => el !== null));
      list.show(
        table<StaffWallet>(
          [
            { label: 'Boutique', value: (w) => h('div', {}, w.boutique_name, h('div', { class: 'muted' }, w.boutique_id)) },
            { label: 'Bookings', value: (w) => charging(w.enabled) },
            { label: 'Available', value: (w) => money(w.available), align: 'right' },
            { label: 'Held', value: (w) => rupees(w.held), align: 'right' },
            { label: 'Last change', value: (w) => (w.has_wallet ? formatDate(w.updated_at) : 'No wallet yet') },
            { label: '', value: (w) => viewButton(() => open(w)) },
          ],
          data.wallets,
          'No boutiques yet: a boutique appears here once it has added a pickup address.',
        ),
      );
      if (!selected && data.wallets.length === 1) open(data.wallets[0]);
    } catch (error) {
      list.error(error);
    }
  };

  const check = button('Check balances', {
    icon: 'scale',
    variant: 'secondary',
    onClick: (b) =>
      void withBusy(b, async () => {
        try {
          const report = await checkWallets();
          checkResult.replaceChildren(
            report.ok
              ? alertBox('success', `All ${report.wallets} wallet(s) match their transactions.`)
              : h(
                  'div',
                  { class: 'alert alert-error alert-block', role: 'alert' },
                  h('strong', {}, `${report.problems.length} difference(s) found`),
                  h('ul', {}, ...report.problems.map((p) => h('li', {}, `${p.boutique_id}: ${p.what}: expected ${rupees(p.expected)}, found ${rupees(p.actual)}`))),
                ),
          );
        } catch (error) {
          checkResult.replaceChildren(errorBox(error));
        }
      }),
  });
  const refresh = button('Refresh', { icon: 'refresh', variant: 'ghost', onClick: (b) => void withBusy(b, () => load()) });

  void load();
  return page('Boutique wallets', notice, panel('Wallets', [check, refresh], checkResult, list.el), detail);
}
