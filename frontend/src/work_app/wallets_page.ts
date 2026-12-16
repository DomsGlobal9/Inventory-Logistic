// Every client's shipping wallet: the list at the left, the chosen one at the right (on a phone, one after the other).
import { h } from '../core/dom';
import { badge, button, iconButton, openModal, withBusy } from '../core/components';
import { icon } from '../core/layout/icons';
import { ask, choice, openForm, paise, plain, row, rows, signedPaise, toast, when } from '../core/ui';
import { CheckoutClosed, payWithCheckout } from '../wallet_app/checkout';
import { listShops } from '../inventory_app/api';
import { listWallets as listBoutiques } from '../wallet_app/api';
import { changed, KIND_NAMES, live, ownerOnly, requestId, walletBadge, walletKind, walletName } from './shared';
import {
  addMargin, addPayment, changeWallet, chargeWeight, checkBooks, checkOnline, correct, listOnline, listWallets, moveMoney, onlineState, openWallet, refundPart,
  settleWallet, shareWallet, startOnline, statement, verifyOnline, type Ref,
} from './api';
import type { Entry, Owner, OwnerKind, WalletRow } from './types';

type Done = () => void;

// ---------- What can be done to a wallet ----------

function openAddPayment(w: WalletRow, done: Done): void {
  const name = walletName(w);
  openForm({
    title: `Add a payment: ${name}`,
    intro: 'For money you can see in the bank. It is added at once.',
    fields: [
      { name: 'amount', label: 'Amount', kind: 'money' },
      { name: 'method', label: 'How', kind: 'choice', options: [{ value: 'BANK', label: 'Bank transfer' }, { value: 'UPI', label: 'UPI' }] },
      { name: 'utr', label: 'Its number', hint: 'The UTR or UPI reference. The same number is never added twice.' },
    ],
    submit: 'Add to the wallet',
    save: async (v, m) => {
      await addPayment(w.wallet_id, m.amount, v.utr, v.method);
      return `${paise(m.amount)} added to ${name}.`;
    },
  }, done);
}

function openOnline(w: WalletRow, owner: Owner, done: Done): void {
  openForm({
    title: `Pay online: ${walletName(w)}`,
    intro: "Opens Razorpay's payment window here.",
    fields: [{ name: 'amount', label: 'Amount', kind: 'money', value: String(Math.max(w.min_recharge_paise, 50000) / 100), hint: `At least ${paise(w.min_recharge_paise)}. Razorpay takes a fee on every payment.` }],
    submit: 'Go to payment',
    save: async (_, m) => {
      const started = await startOnline(owner, m.amount / 100);
      void (async () => {
        let paid = false;
        try {
          const answer = await payWithCheckout(started.checkout, { name: walletName(w) });
          paid = true;
          const after = await verifyOnline(owner, started.recharge.id, answer);
          toast(after.status === 'PAID' ? `${paise(Math.round((after.credited ?? after.amount) * 100))} added.` : 'Paid. Razorpay is still confirming it.');
        } catch (error) {
          // Paid, and only our confirmation did not come through: the money is safe, and our own check adds it.
          if (paid) toast('Paid. It is added within a few minutes by itself, or press Check under Online payments.');
          else toast(error instanceof CheckoutClosed ? 'Closed without paying.' : plain(error), error instanceof CheckoutClosed ? 'ok' : 'off');
        }
        done();
      })();
    },
  }, () => undefined);
}

function openOnlineList(w: WalletRow, owner: Owner, done: Done): void {
  openModal(`Online payments: ${walletName(w)}`, () => {
    const view = live(async () => [rows((await listOnline(owner)).map((r) => row({
      title: `₹${r.amount.toLocaleString('en-IN')}`,
      sub: `${when(r.created_at)}${r.message ? `. ${r.message}` : ''}${r.credited !== null && r.fee ? `. Fee ₹${r.fee}` : ''}`,
      side: r.status === 'PAID' ? badge('Added', 'ok') : r.status === 'FAILED' ? badge('Not started', 'off') : null,
      actions: r.status === 'CREATED' ? [button('Check', { small: true, variant: 'secondary', onClick: (b) => void withBusy(b, async () => {
        try {
          const after = await checkOnline(owner, r.id);
          toast(after.status === 'PAID' ? 'Found it: the money is added.' : after.message ?? 'Not paid yet.');
          await view.reload();
          done();
        } catch (error) {
          toast(plain(error), 'off');
        }
      }) })] : undefined,
    })), 'No online payments yet.')]);
    return view.el;
  }, 'md');
}

function openCorrection(w: WalletRow, done: Done): void {
  const id = requestId();
  openForm({
    title: `Correct: ${walletName(w)}`,
    intro: 'Nothing is ever changed or deleted: this adds one more line, with your name and the reason.',
    fields: [
      { name: 'way', label: 'What', kind: 'choice', options: [{ value: '+', label: 'Give' }, { value: '-', label: 'Take' }] },
      { name: 'amount', label: 'Amount', kind: 'money' },
      { name: 'reason', label: 'Why', hint: 'The client sees this.' },
    ],
    submit: 'Save',
    save: async (v, m) => {
      await correct(w.wallet_id, v.way === '-' ? -m.amount : m.amount, v.reason, id);
      return 'Saved.';
    },
  }, done);
}

function openLimits(w: WalletRow, done: Done): void {
  openForm({
    title: `Limits: ${walletName(w)}`,
    fields: [
      { name: 'extra', label: 'May go below ₹0 by', kind: 'money', optional: true, hint: 'Empty: the usual limit from Settings.', value: String(w.extra_limit_paise / 100) },
      { name: 'low', label: 'Warn when less than', kind: 'money', optional: true, hint: 'Empty: the usual line from Settings.', value: String(w.low_line_paise / 100) },
      { name: 'margin', label: 'Our margin for this client', kind: 'money', optional: true, hint: 'Empty: no change. New parcels only.' },
      { name: 'cod', label: 'A debt may be taken from its COD cash', kind: 'choice', value: w.cod_set_off_agreed_at ? 'yes' : 'no', options: [{ value: 'no', label: 'No' }, { value: 'yes', label: 'Yes, the client agreed' }] },
    ],
    submit: 'Save',
    save: async (v, m) => {
      // Only what was changed: an untouched box must not turn the usual limit into this client's own, or the other way round.
      const changes: Parameters<typeof changeWallet>[1] = {};
      if (v.extra !== String(w.extra_limit_paise / 100)) changes.extra_limit_paise = v.extra ? m.extra : null;
      if (v.low !== String(w.low_line_paise / 100)) changes.low_balance_paise = v.low ? m.low : null;
      if ((v.cod === 'yes') !== !!w.cod_set_off_agreed_at) changes.cod_set_off_agreed = v.cod === 'yes';
      if (Object.keys(changes).length) await changeWallet(w.wallet_id, changes);
      if (v.margin) await addMargin(w.wallet_id, m.margin);
      return 'Saved.';
    },
  }, done);
}

function openMove(w: WalletRow, all: WalletRow[], done: Done): void {
  const id = requestId();
  openForm({
    title: `Move money from ${walletName(w)}`,
    intro: 'For money that went to the wrong client. Both statements show it.',
    fields: [
      { name: 'to', label: 'To', kind: 'list', options: [{ value: '', label: 'Choose a client' }, ...all.filter((o) => o.wallet_id !== w.wallet_id).map((o) => ({ value: String(o.wallet_id), label: walletName(o) }))] },
      { name: 'amount', label: 'Amount', kind: 'money' },
      { name: 'reason', label: 'Why' },
    ],
    submit: 'Move',
    save: async (v, m) => {
      await moveMoney(w.wallet_id, Number(v.to), m.amount, v.reason, id);
      return 'Moved.';
    },
  }, done);
}

function openShare(w: WalletRow, done: Done): void {
  openForm({
    title: 'One wallet for two',
    intro: `For one client with a shop and a boutique: both then use the money of ${walletName(w)}. Works only while the other has not used its own wallet.`,
    fields: [
      { name: 'kind', label: 'Also for this', kind: 'choice', options: [{ value: 'boutique', label: 'Boutique' }, { value: 'shop', label: 'Shop' }] },
      { name: 'owner', label: 'Its ID', hint: "The shop's client ID, or the boutique's number in the CRM." },
    ],
    submit: 'Share the wallet',
    save: async (v) => {
      await shareWallet(w.wallet_id, { kind: v.kind as OwnerKind, owner_id: v.owner });
      return 'They share this wallet now.';
    },
  }, done);
}

function openLeft(w: WalletRow, done: Done): void {
  const id = requestId();
  const owed = w.balance_paise;
  openForm({
    title: `${walletName(w)} has left`,
    intro: owed > 0 ? `Send ${paise(owed)} back to them first. This then brings the wallet to ₹0.` : owed < 0 ? `They owe ${paise(-owed)}. This brings the wallet to ₹0: do it once they have paid, or you let it go.` : 'The wallet is at ₹0 already.',
    fields: [{ name: 'reason', label: 'What was agreed' }],
    submit: 'Bring to ₹0',
    danger: true,
    save: async (v) => {
      await settleWallet(w.wallet_id, v.reason, id);
      return 'The wallet is at ₹0.';
    },
  }, done);
}

async function switchCharging(w: WalletRow, done: Done): Promise<void> {
  const on = !w.in_use;
  const name = walletName(w);
  if (!await ask(on ? `Charge ${name} for parcels?` : `Stop charging ${name}?`, { yes: on ? 'Yes, charge the wallet' : 'Yes, stop', detail: on ? 'From now on every parcel is paid from this wallet. With too little money, parcels wait.' : 'Parcels are booked as before, and nothing is taken from the wallet. ScaleEzy pays the courier.' })) return;
  try {
    await changeWallet(w.wallet_id, { enforced: on });
    toast(on ? 'Parcels are paid from the wallet now.' : 'The wallet is not charged any more.');
    done();
  } catch (error) {
    toast(plain(error), 'off');
  }
}

// ---------- One line of the statement ----------

function openEntry(e: Entry, done: Done): void {
  const ref = e.ref_kind && e.ref_id ? ({ kind: e.ref_kind, id: e.ref_id } as Ref) : null;
  openModal(e.text, (close) => h('div', { class: 'stack' },
    h('dl', { class: 'kv' }, h('dt', {}, 'Amount'), h('dd', {}, e.amount_paise ? signedPaise(e.amount_paise) : `${paise(Math.abs(e.held_paise))} ${e.held_paise > 0 ? 'set aside' : 'freed'}`), h('dt', {}, 'Balance after'), h('dd', {}, paise(e.balance_after)),
      h('dt', {}, 'When'), h('dd', {}, when(e.created_at)), h('dt', {}, 'By'), h('dd', {}, e.by), ...(e.reason ? [h('dt', {}, 'Why'), h('dd', {}, e.reason)] : []), ...(e.utr ? [h('dt', {}, 'Number'), h('dd', {}, e.utr)] : []), ...(ref ? [h('dt', {}, ref.kind === 'parcel' ? 'Parcel' : 'Order'), h('dd', {}, e.ref_name ?? ref.id)] : [])),
    ref && e.kind === 'charge' ? ownerOnly(() => h('div', { class: 'modal-actions' },
      button('Give part back', { variant: 'secondary', onClick: () => {
        close();
        const id = requestId();
        openForm({ title: 'Give part back', intro: 'When the courier gave something back, for example for less weight.', fields: [{ name: 'amount', label: 'Amount', kind: 'money' }, { name: 'reason', label: 'Why' }], submit: 'Give back',
          save: async (v, m) => { await refundPart(ref, m.amount, v.reason, id); return 'Given back.'; } }, done);
      } }),
      button('Charge extra weight', { variant: 'secondary', onClick: () => {
        close();
        openForm({ title: 'Extra weight', intro: 'The courier weighed more than was packed. GST is added, and the client can say it is wrong.',
          fields: [{ name: 'cost', label: 'The courier billed us', kind: 'money', hint: "As it stands on the courier's bill." }, { name: 'charged', label: 'They weighed (kg)', kind: 'number' }, { name: 'packed', label: 'Packed (kg)', kind: 'number', optional: true }, { name: 'proof', label: 'Link to their photo', hint: 'Starts with https://. The client sees it.' }],
          submit: 'Charge the wallet', save: async (v, m) => { await chargeWeight(ref, m.cost, v.charged, v.packed || undefined, v.proof); return 'Charged.'; } }, done);
      } }))) : null), 'sm');
}

// ---------- One wallet ----------

function walletPanel(w: WalletRow, all: WalletRow[], back: () => void, done: Done): HTMLElement {
  const entries = h('div', { class: 'stack' });
  const list = h('div', { class: 'rows' });
  let everything = false;
  const more = button('Show older', { variant: 'secondary', onClick: (b) => void withBusy(b, () => load(next)) });
  let next: number | undefined;
  const load = async (before?: number) => {
    try {
      const page = await statement(w.wallet_id, before);
      next = page.next_before ?? undefined;
      list.append(...page.entries.filter((e) => everything || e.amount_paise !== 0).map((e) => row({
        title: e.ref_name ? `${e.text}: ${e.ref_name}` : e.text, sub: [when(e.created_at), e.reason].filter(Boolean).join('. '),
        side: e.amount_paise ? h('span', { class: e.amount_paise > 0 ? 'text-ok' : null }, signedPaise(e.amount_paise)) : h('span', { class: 'muted' }, paise(Math.abs(e.held_paise))),
        onOpen: () => openEntry(e, done),
      })));
      if (!list.childElementCount && next) return void (await load(next)); // a page of set-aside lines only
      entries.replaceChildren(list.childElementCount ? list : h('p', { class: 'empty' }, 'No money has moved yet.'), ...(next ? [more] : []));
    } catch (error) {
      entries.replaceChildren(h('p', { class: 'empty' }, plain(error)));
    }
  };
  entries.append(h('p', { class: 'empty' }, 'Loading…'));
  void load();

  const shows = choice([{ value: 'moved', label: 'In and out' }, { value: 'all', label: 'With money set aside' }], 'moved', 'Show', (v) => { everything = v === 'all'; list.replaceChildren(); void load(); });

  const payer = w.owners[0];
  const tools = () => openModal(walletName(w), (close) => {
    const item = (label: string, go: () => void) => h('button', { type: 'button', class: 'option', onclick: () => { close(); go(); } }, h('span', {}, label), icon('chevronRight', 16));
    return h('div', {}, item(w.in_use ? 'Stop charging parcels to it' : 'Charge parcels to it', () => void switchCharging(w, done)), payer ? item('Pay online', () => void tryOnline(w, payer, done)) : null, payer ? item('Online payments', () => openOnlineList(w, payer, done)) : null,
      item('Correct a mistake', () => openCorrection(w, done)), item('Limits and margin', () => openLimits(w, done)), item('Move money to another client', () => openMove(w, all, done)), item('Share it with their shop or boutique', () => openShare(w, done)), item('The client has left', () => openLeft(w, done)));
  }, 'sm');

  return h('div', { class: 'stack' },
    h('button', { type: 'button', class: 'back', onclick: back }, icon('chevronLeft', 16), 'All wallets'),
    h('div', { class: 'card-header' }, h('div', {}, h('h2', {}, walletName(w)), h('p', { class: 'muted' }, `${walletKind(w)}. ${w.in_use ? 'Parcels are paid from this wallet.' : 'Parcels are not charged.'}`)),
      ownerOnly(() => h('div', { class: 'row-actions' }, button('More', { variant: 'secondary', onClick: tools }), button('Add payment', { onClick: () => openAddPayment(w, done) })))),
    h('div', { class: 'card' }, h('div', { class: 'figures' },
      ...([['Balance', w.balance_paise], ['Set aside for parcels', w.held_paise], ['Can spend', w.can_spend_paise]] as [string, number][]).map(([label, n]) => h('div', {}, h('div', { class: 'muted' }, label), h('div', { class: `big${n < 0 ? ' text-off' : ''}` }, paise(n)))))),
    shows.el, entries);
}

async function tryOnline(w: WalletRow, owner: Owner, done: Done): Promise<void> {
  try {
    const state = await onlineState(owner);
    if (!state.recharge_enabled) return openModal('Online payment is off', () => h('p', {}, state.recharge_message ?? 'It is not set up on this server.'), 'sm');
    openOnline(w, owner, done);
  } catch (error) {
    toast(plain(error), 'off');
  }
}

async function openNew(have: WalletRow[], done: (w: WalletRow) => void): Promise<void> {
  const taken = new Set(have.flatMap((w) => w.owners.map((o) => `${o.kind}:${o.owner_id}`)));
  const [shops, boutiques] = await Promise.all([listShops().catch(() => []), listBoutiques().then((b) => b.wallets).catch(() => [])]);
  const options = [...shops.map((s) => ({ value: `shop:${s.client_id}`, label: `${s.name ?? s.client_id} (shop)` })), ...boutiques.map((b) => ({ value: `boutique:${b.boutique_id}`, label: `${b.boutique_name} (boutique)` }))].filter((o) => !taken.has(o.value));
  let made: WalletRow | null = null;
  openForm({
    title: 'Open a wallet',
    intro: options.length ? 'It starts at ₹0, and nothing is charged until you switch charging on.' : 'Every shop and boutique we know has a wallet already.',
    fields: options.length ? [{ name: 'who', label: 'For', kind: 'list', options: [{ value: '', label: 'Choose a client' }, ...options] }] : [],
    submit: options.length ? 'Open' : 'Close',
    save: async (v) => {
      if (!v.who) return;
      const at = v.who.indexOf(':');
      made = await openWallet({ kind: v.who.slice(0, at) as OwnerKind, owner_id: v.who.slice(at + 1) });
      const label = options.find((o) => o.value === v.who)!.label.replace(/ \((shop|boutique)\)$/, '');
      if (!made.name) await changeWallet(made.wallet_id, { name: label });
    },
  }, () => made && done(made));
}

export function renderWalletsPage(params: URLSearchParams): HTMLElement {
  let chosen = Number(params.get('id')) || 0;
  let show = 'all';
  let find = '';
  let all: WalletRow[] = [];
  const listArea = h('div', {});
  const detail = h('div', { class: 'stack' });
  const split = h('div', { class: 'split' });
  const reload = async () => {
    try {
      all = (await listWallets()).wallets.sort((a, b) => walletName(a).localeCompare(walletName(b)));
      draw();
      drawDetail();
    } catch (error) {
      listArea.replaceChildren(h('p', { class: 'empty' }, plain(error)));
    }
  };
  const done = () => { void reload(); changed(); };
  const draw = () => {
    const seen = all.filter((w) => (show === 'all' || (show === 'low' ? w.low : w.balance_paise - w.held_paise < 0)) && `${walletName(w)} ${w.owners.map((o) => o.owner_id)}`.toLowerCase().includes(find));
    listArea.replaceChildren(rows(seen.map((w) => row({ title: walletName(w), sub: w.owners.map((o) => KIND_NAMES[o.kind]).join(' and '), side: h('span', { class: w.balance_paise < 0 ? 'text-off' : null }, paise(w.balance_paise)), sideSub: walletBadge(w), selected: w.wallet_id === chosen, onOpen: () => pick(w.wallet_id) })),
      all.length ? 'Nobody here.' : 'No wallets yet. Open one for a client.'));
  };
  const drawDetail = () => {
    const w = all.find((x) => x.wallet_id === chosen);
    split.classList.toggle('is-open', !!w);
    detail.replaceChildren(w ? walletPanel(w, all, () => pick(0), done) : h('p', { class: 'empty' }, all.length ? 'Choose a wallet.' : ''));
  };
  const pick = (id: number) => { chosen = id; draw(); drawDetail(); };
  const search = h('input', { type: 'search', placeholder: 'Find a client', 'aria-label': 'Find a client' });
  search.addEventListener('input', () => { find = search.value.trim().toLowerCase(); draw(); });
  const filter = choice([{ value: 'all', label: 'All' }, { value: 'low', label: 'Low' }, { value: 'owes', label: 'Owes' }], show, 'Show', (v) => { show = v; draw(); });

  split.append(
    h('div', { class: 'stack' }, h('div', { class: 'toolbar' }, filter.el, h('div', { class: 'row-actions' },
      iconButton('check', 'Check that every wallet adds up', { onClick: (b) => void withBusy(b, async () => { try { const r = await checkBooks(); toast(r.ok ? `All ${r.wallets} wallets add up.` : `${r.problems.length} do not add up. See Today.`, r.ok ? 'ok' : 'off'); } catch (e) { toast(plain(e), 'off'); } }) }),
      ownerOnly(() => iconButton('plus', 'Open a wallet', { variant: 'secondary', onClick: () => void openNew(all, (w) => { chosen = w.wallet_id; done(); }) })))), h('div', { class: 'search' }, icon('search', 16), search), listArea),
    detail,
  );
  listArea.append(h('p', { class: 'empty' }, 'Loading…'));
  void reload();
  return split;
}
