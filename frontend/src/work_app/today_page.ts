// Everything that needs a person now, each with the button that settles it, and what is left in our own accounts.
import { h } from '../core/dom';
import { badge, button, iconButton, openModal, withBusy } from '../core/components';
import { openForm, paise, row, rows, when } from '../core/ui';
import { ACCOUNT_NAMES, changed, live, ownerOnly, walletName } from './shared';
import { approveExtra, claimPaid, closeIssue, decideBooking, listAccounts, listCod, listIssues, listPayments, listPickups, listWallets, setBalance, weRecharged, type Ref } from './api';
import { openConfirm } from './payments_page';
import { openPickup } from './pickups_page';
import type { Account, AccountId, Issue, Pickup, WalletRow } from './types';

// Titles for what the server noticed. `message` says the rest, with names and numbers.
const TITLES: Record<string, string> = {
  'waiting-for-us': 'A parcel waits for our money',
  'booking-unclear': 'Was this parcel booked or not?',
  'partner-low': 'Our courier money is running out',
  'partner-empty': 'Our courier account is empty',
  'partner-login': 'A courier refuses our login',
  claim: 'Claim a lost parcel',
  'store-setup': 'A store address needs you',
  'delivery-failed': 'A failed delivery needs you',
  'weight-dispute': 'Extra weight is disputed',
  'settle-wallet': 'A shop has left with money in its wallet',
  'books-differ': 'A wallet does not add up',
  'bill-differs': 'A courier bill is different',
  'bill-unknown': 'A courier bill we do not know',
  'booked-twice': 'A parcel may be booked twice',
  'booked-unpaid': 'Booked, and not paid from the wallet',
  'leftover-order': 'An order is left at the courier',
  'cancelled-after-pickup': 'Cancelled after it was collected',
  'cod-late': 'COD cash is late',
  'cod-differs': 'COD cash is different',
  'razorpay-login': 'Razorpay refuses our keys',
  'razorpay-paid-twice': 'A recharge was paid twice',
  'razorpay-differs': 'A payment does not match',
  'razorpay-dispute': 'A payment is disputed',
};

const subject = (i: Issue) => i.key.slice(i.key.indexOf(':') + 1);

export function openRecharged(account: AccountId, done: () => void): void {
  openForm({
    title: `Recharged ${ACCOUNT_NAMES[account]}`,
    intro: 'Parcels that were waiting for our money are tried again at once.',
    fields: [{ name: 'amount', label: 'You added', kind: 'money' }],
    submit: 'Save',
    save: async (_, m) => {
      await weRecharged(account, m.amount);
      return 'Saved. Waiting parcels are being tried again.';
    },
  }, done);
}

export function openBalance(a: Account, done: () => void): void {
  openForm({
    title: `${ACCOUNT_NAMES[a.account]}: what is there now`,
    fields: [{ name: 'balance', label: 'Balance', kind: 'money', signed: true, value: a.balance_paise === null ? '' : String(a.balance_paise / 100) }],
    submit: 'Save',
    save: async (_, m) => {
      await setBalance(a.account, m.balance);
      return 'Saved.';
    },
  }, done);
}

function openDecide(parcel: string, message: string, done: () => void): void {
  openForm({
    title: 'Was it booked?',
    intro: `${message} Look in the courier's own panel first.`,
    fields: [
      { name: 'booked', label: 'In their panel', kind: 'choice', value: 'no', options: [{ value: 'no', label: 'Not booked', hint: 'The money goes back, and the shop can book it again.' }, { value: 'yes', label: 'Booked', hint: 'The wallet pays for it. Type its tracking number.' }] },
      { name: 'awb', label: 'Tracking number', optional: true },
      { name: 'courier', label: 'Courier', optional: true },
    ],
    submit: 'Save',
    save: async (v) => {
      await decideBooking(parcel, v.booked === 'yes', v.awb || undefined, v.courier || undefined);
      return v.booked === 'yes' ? 'Saved as booked.' : 'Saved as not booked.';
    },
  }, done);
}

function openDone(i: Issue, done: () => void): void {
  openForm({
    title: TITLES[i.kind] ?? 'To look at',
    intro: i.message,
    fields: [{ name: 'note', label: 'What did you do?', optional: true }],
    submit: 'It is settled',
    save: async (v) => {
      await closeIssue(i.id, v.note || undefined);
    },
  }, done);
}

/** The buttons of one problem: the thing that solves it first, else "it is settled". */
function actions(i: Issue, done: () => void): (HTMLElement | null)[] {
  const open = (label: string, go: () => void, main = true) => button(label, { small: true, variant: main ? 'primary' : 'secondary', onClick: go });
  const about = subject(i);
  const settled = open('It is settled', () => openDone(i, done), false);
  const link = (label: string, path: string) => h('a', { class: 'btn btn-sm', href: `#/${path}` }, label);
  switch (i.kind) {
    case 'waiting-for-us':
      return [ownerOnly(() => button('Pay the extra and book', { small: true, onClick: (b) => void withBusy(b, async () => { await openExtra(about, i.message, done); }) }))];
    case 'booking-unclear':
      return [ownerOnly(() => open('Answer', () => openDecide(about, i.message, done)))];
    case 'partner-low':
    case 'partner-empty':
      return [ownerOnly(() => open('I recharged it', () => openRecharged(about as AccountId, done)))];
    case 'claim': {
      const [kind, id] = [about.slice(0, about.indexOf(':')), about.slice(about.indexOf(':') + 1)];
      return [ownerOnly(() => open('They paid', () => openForm({
        title: 'The courier paid for it',
        intro: 'This is owed to the shop: it is added to its COD cash, to be paid out.',
        fields: [{ name: 'amount', label: 'They paid', kind: 'money' }],
        submit: 'Save',
        save: async (_, m) => { await claimPaid({ kind, id } as Ref, m.amount); return 'Saved.'; },
      }, done))), settled];
    }
    case 'delivery-failed':
      return [link('See it', about.startsWith('shipment:') ? 'parcels/boutiques' : 'parcels/shops'), settled];
    case 'store-setup':
      return [link('Open', 'clients/addresses')];
    case 'weight-dispute':
      return [link('Open', 'wallets/weight')];
    case 'settle-wallet':
      return [link('Open wallet', `wallets?id=${about}`), settled];
    default:
      return [settled];
  }
}

async function openExtra(parcel: string, message: string, done: () => void): Promise<void> {
  openForm({
    title: 'Book it at our cost?',
    intro: `${message} The shop pays the price it was shown; ScaleEzy pays the difference. The courier is booked at once.`,
    fields: [],
    submit: 'Yes, book it',
    save: async () => {
      await approveExtra(parcel);
      return 'The parcel is being booked.';
    },
  }, done);
}

function accountTile(a: Account, done: () => void): HTMLElement {
  const words = a.level === 'urgent' ? badge(a.days_left ? 'Less than a day left' : 'Empty', 'off') : a.level === 'low' ? badge(`${a.days_left} days left`, 'warn')
    : a.level === 'unknown' ? badge('Not known') : a.days_left !== null ? badge(`${a.days_left} days left`, 'ok') : null;
  const body = [h('span', { class: 'muted' }, ACCOUNT_NAMES[a.account]), h('span', { class: 'big' }, paise(a.balance_paise)), words];
  return ownerOnly(() => h('button', { type: 'button', class: 'tile', title: 'Change', onclick: () => openAccount(a, done) }, ...body)) ?? h('div', { class: 'tile' }, ...body);
}

function openAccount(a: Account, done: () => void): void {
  if (a.account === 'bank') return openBalance(a, done);
  openModal(ACCOUNT_NAMES[a.account], (close) => h('div', { class: 'stack' },
    h('div', { class: 'figures' }, h('div', {}, h('div', { class: 'muted' }, 'Should be there now'), h('div', { class: 'big' }, paise(a.balance_paise))), h('div', {}, h('div', { class: 'muted' }, 'Spent in a day'), h('div', { class: 'big' }, paise(a.spend_per_day_paise)))),
    h('p', { class: 'muted' }, a.recorded_at ? `${a.source === 'PARTNER' ? 'Read from them' : 'Typed in'} ${when(a.recorded_at).toLowerCase()}, less what was booked since.` : 'Nobody has typed in a balance yet.'),
    h('div', { class: 'modal-actions' }, button('I recharged it', { onClick: () => { close(); openRecharged(a.account, done); } }), button('Type in the balance', { variant: 'secondary', onClick: () => { close(); openBalance(a, done); } }))), 'sm');
}

/** Addresses to approve, and approved ones a courier has a problem with. */
async function openPickups(): Promise<Pickup[]> {
  const [fresh, checking] = await Promise.all([listPickups('PENDING_APPROVAL'), listPickups('VERIFYING')]);
  return [...fresh.pickups, ...checking.pickups.filter((p) => p.problem && (!p.retry_at || (p.tries ?? 0) >= 4))];
}

/** How many things wait, for the numbers in the menu. */
export async function waiting(): Promise<{ today: number; wallets: number; clients: number }> {
  const [issues, payments, pickups] = await Promise.all([listIssues(), listPayments('PENDING'), openPickups()]);
  return { today: issues.length + payments.length + pickups.length, wallets: payments.length, clients: pickups.length + issues.filter((i) => i.kind === 'store-setup').length };
}

export function renderTodayPage(): HTMLElement {
  const head = h('p', { class: 'muted' }, ' ');
  const view = live(async () => {
    const [issues, payments, pickups, accounts, { wallets, safety }, cod] = await Promise.all([listIssues(), listPayments('PENDING'), openPickups(), listAccounts(), listWallets(), listCod()]);
    const done = () => { void view.reload(); changed(); };
    const name = new Map(wallets.map((w: WalletRow) => [w.wallet_id, walletName(w)]));
    const order = { urgent: 0, warn: 1, info: 2 };
    const items = [
      ...[...issues].sort((a, b) => order[a.severity] - order[b.severity]).map((i) => [order[i.severity], row({
        title: h('span', {}, TITLES[i.kind] ?? 'To look at', ' ', i.severity === 'urgent' ? badge('Urgent', 'off') : null), sub: `${/[.?!]$/.test(i.message) ? i.message : `${i.message}.`} ${when(i.opened_at)}`, actions: actions(i, done) })] as const),
      ...payments.map((p) => [1, row({ title: `${name.get(p.wallet_id) ?? 'A client'} paid ${paise(p.amount_paise)}?`, sub: `${p.method === 'BANK' ? 'Bank' : 'UPI'} number ${p.utr}. ${when(p.created_at)}`,
        actions: [ownerOnly(() => button('Look and confirm', { small: true, onClick: () => openConfirm(p, name.get(p.wallet_id) ?? 'A client', done) }))] })] as const),
      ...pickups.map((p) => [1, row({ title: `${p.problem ? 'A courier has a problem with the address' : 'New pickup address'}: ${p.boutique_name ?? p.boutique_id}`, sub: `${p.address}, ${p.city} ${p.pincode}`, actions: [button('Open', { small: true, onClick: () => openPickup(p, done) })] })] as const),
    ].sort((a, b) => a[0] - b[0]).map((x) => x[1]);
    head.textContent = items.length ? `${items.length} ${items.length === 1 ? 'thing needs' : 'things need'} you` : 'Nothing needs you now';
    const pay = cod.reduce((sum, c) => sum + Math.max(c.to_pay_paise, 0), 0);
    return [
      rows(items, 'All settled. New things appear here by themselves.'),
      h('p', { class: 'group-title' }, 'Money'),
      h('div', { class: 'tiles' }, ...accounts.map((a) => accountTile(a, done)),
        h('a', { class: 'tile', href: '#/wallets' }, h('span', { class: 'muted' }, "Clients' money with us"), h('span', { class: 'big' }, paise(safety.shops_have_paise)), safety.covered === null ? badge('Balances not all known') : safety.covered ? badge('Covered', 'ok') : badge(`Short by ${paise(safety.short_paise)}`, 'off')),
        h('a', { class: 'tile', href: '#/cod' }, h('span', { class: 'muted' }, 'COD cash to pay out'), h('span', { class: 'big' }, paise(pay)))),
    ];
  });
  return h('div', { class: 'page' }, h('header', { class: 'page-header' }, h('div', {}, h('h1', {}, 'Today'), head), iconButton('refresh', 'Refresh', { onClick: (b) => void withBusy(b, view.reload) })), view.el);
}
