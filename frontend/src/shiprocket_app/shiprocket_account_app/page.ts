import { h } from '../../core/dom';
import { alertBox, dash, page, resultArea, rupees, table, tabs } from '../../core/components';
import { pager } from '../../core/pagination';
import { getDiscrepancies, getStatement, getWalletBalance } from './api';
import type { StatementEntry } from './types';

function walletCard(): HTMLElement {
  const wallet = resultArea();
  wallet.loading();
  getWalletBalance()
    .then((w) =>
      wallet.show(
        h('div', { class: 'stat' }, h('span', { class: 'muted' }, 'Wallet balance'), h('span', { class: 'stat-value' }, rupees(w.balance))),
        w.balance < 200 ? alertBox('warning', 'Low balance: recharge before assigning couriers (AWB).') : null,
      ),
    )
    .catch((error) => wallet.error(error));
  return h('section', { class: 'card' }, wallet.el);
}

function statementTab(): HTMLElement {
  const area = resultArea();
  const load = async (pageNumber = 1) => {
    area.loading();
    try {
      const data = await getStatement(pageNumber);
      area.show(
        table<StatementEntry>(
          [
            { label: 'Date', value: (e) => dash(e.created_at) },
            { label: 'Description', value: (e) => dash(e.description), wrap: true },
            { label: 'Order / AWB', value: (e) => [e.channel_order_id ?? e.order_id, e.awb_code].filter(Boolean).join(' · ') || '—' },
            { label: 'Debit', value: (e) => rupees(e.debit_amount), align: 'right' },
            { label: 'Credit', value: (e) => rupees(e.credit_amount), align: 'right' },
            { label: 'Balance', value: (e) => rupees(e.balance_amount), align: 'right' },
          ],
          data.entries,
          'No transactions yet',
        ),
        pager(data.pagination, (p) => void load(p), 'entry'),
      );
    } catch (error) {
      area.error(error);
    }
  };
  void load();
  return area.el;
}

function discrepanciesTab(): HTMLElement {
  const area = resultArea();
  area.loading();
  getDiscrepancies()
    .then((d) =>
      area.show(
        d.total === 0
          ? alertBox('success', d.message ?? 'No weight discrepancies')
          : h('div', { class: 'stack' }, alertBox('warning', d.message ?? `${d.total} discrepancy(ies)`), h('pre', { class: 'json' }, JSON.stringify(d.discrepancies, null, 2))),
      ),
    )
    .catch((error) => area.error(error));
  return area.el;
}

export function renderAccountPage(): HTMLElement {
  return page(
    'Account',
    walletCard(),
    h('section', { class: 'card' }, tabs([
      { label: 'Statement', render: statementTab },
      { label: 'Weight discrepancies', render: discrepanciesTab },
    ])),
  );
}
