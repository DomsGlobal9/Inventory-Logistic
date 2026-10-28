import { h } from '../../core/dom';
import { alertBox, card, dash, page, resultArea, table } from '../../core/components';
import { pager } from '../../core/pagination';
import { getDiscrepancies, getStatement, getWalletBalance } from './api';
import type { StatementEntry } from './types';

const rupees = (value: number | null) => (value === null ? '—' : `₹${value.toFixed(2)}`);

export function renderAccountPage(): HTMLElement {
  const wallet = resultArea();
  const statement = resultArea();
  const discrepancies = resultArea();

  wallet.loading();
  getWalletBalance()
    .then((w) =>
      wallet.show(
        h('div', { class: 'stat' }, h('span', { class: 'stat-value' }, rupees(w.balance)), h('span', { class: 'muted' }, 'available for courier charges')),
        w.balance < 200 ? alertBox('warning', 'Low balance: recharge the Shiprocket wallet before assigning couriers (AWB).') : null,
      ),
    )
    .catch((error) => wallet.error(error));

  const loadStatement = async (pageNumber = 1) => {
    statement.loading();
    try {
      const data = await getStatement(pageNumber);
      statement.show(
        table<StatementEntry>(
          [
            { label: 'Date', value: (e) => dash(e.created_at) },
            { label: 'Description', value: (e) => dash(e.description) },
            { label: 'Order / AWB', value: (e) => [e.channel_order_id ?? e.order_id, e.awb_code].filter(Boolean).join(' · ') || '—' },
            { label: 'Debit', value: (e) => rupees(e.debit_amount), align: 'right' },
            { label: 'Credit', value: (e) => rupees(e.credit_amount), align: 'right' },
            { label: 'Balance', value: (e) => rupees(e.balance_amount), align: 'right' },
          ],
          data.entries,
          'No transactions yet',
        ),
        pager(data.pagination, (p) => void loadStatement(p), 'entry'),
      );
    } catch (error) {
      statement.error(error);
    }
  };
  void loadStatement();

  discrepancies.loading();
  getDiscrepancies()
    .then((d) =>
      discrepancies.show(
        d.total === 0
          ? alertBox('success', d.message ?? 'No weight discrepancies')
          : h(
              'div',
              { class: 'stack' },
              alertBox('warning', d.message ?? `${d.total} discrepancy(ies)`),
              h('pre', { class: 'json' }, JSON.stringify(d.discrepancies, null, 2)),
            ),
      ),
    )
    .catch((error) => discrepancies.error(error));

  return page(
    'Account',
    'Shiprocket wallet, transactions and weight discrepancies (read-only).',
    card('Wallet balance', wallet.el),
    card('Statement', statement.el),
    card('Weight discrepancies', h('p', { class: 'muted' }, 'When the courier weighs a parcel heavier than declared, Shiprocket charges the difference.'), discrepancies.el),
  );
}
