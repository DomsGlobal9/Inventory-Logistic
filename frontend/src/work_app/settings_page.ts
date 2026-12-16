// The rules for every wallet. Each change is written down with who made it.
import { h } from '../core/dom';
import { button } from '../core/components';
import { ask, openForm, paise, row, rows, when, type FormDef } from '../core/ui';
import { live, ownerOnly, walletName } from './shared';
import { addMargin, getSettings, listWallets, saveSettings } from './api';
import type { MoneySettings } from './types';

type Key = keyof MoneySettings;
interface Rule {
  key: Key;
  title: string;
  says: string;
  kind: 'money' | 'number' | 'choice';
  options?: { value: string; label: string; hint?: string }[];
  empty?: string; // what an empty box means
}

const YES_NO = [{ value: 'false', label: 'No' }, { value: 'true', label: 'Yes' }];
const GROUPS: { title: string; rules: Rule[] }[] = [
  { title: 'Price of a parcel', rules: [
    { key: 'margin_paise', title: 'Our margin', says: "Added to the courier's price, for every parcel.", kind: 'money' },
    { key: 'gst_percent', title: 'GST', says: 'Percent added to the price.', kind: 'number' },
    { key: 'ithink_rate_includes_gst', title: "iThink's prices include GST", says: 'Checked on 11 December: yes. GST is then added only to our margin.', kind: 'choice', options: YES_NO },
    { key: 'shiprocket_rate_includes_gst', title: "Shiprocket's prices include GST", says: 'Check a Shiprocket invoice. If yes, GST is added only to our margin.', kind: 'choice', options: YES_NO },
    { key: 'absorb_cap_paise', title: 'We pay extra, up to', says: 'When only a dearer courier takes the parcel. Above this, it waits for you on Today.', kind: 'money' },
    { key: 'return_percent', title: 'Price of a return', says: 'Percent of the way there, when the courier does not say.', kind: 'number' },
  ] },
  { title: 'Wallets', rules: [
    { key: 'enabled', title: 'Every client pays from a wallet', says: 'No: only the clients you switched on one by one.', kind: 'choice', options: [{ value: 'false', label: 'No', hint: 'Only the clients you switched on.' }, { value: 'true', label: 'Yes, all of them', hint: 'Parcels of a client without money will wait.' }] },
    { key: 'min_recharge_paise', title: 'Smallest recharge', says: 'For clients who pay themselves.', kind: 'money' },
    { key: 'auto_extra_limit_paise', title: 'May go below ₹0 by', says: 'After the first recharge.', kind: 'money' },
    { key: 'low_wallet_paise', title: 'Low balance', says: 'Warn the client when less than this is left.', kind: 'money' },
    { key: 'razorpay_fee_paid_by', title: "Who pays Razorpay's fee", says: 'About 2% and GST, on online payments.', kind: 'choice', options: [{ value: 'shop', label: 'The client', hint: '₹500 paid adds about ₹488.' }, { value: 'scaleezy', label: 'ScaleEzy', hint: '₹500 paid adds ₹500.' }] },
  ] },
  { title: 'Pickup addresses', rules: [
    { key: 'store_registration', title: 'Register addresses with the couriers by themselves', says: "Shops' stores and boutiques' addresses go to Shiprocket and iThink without anyone approving them.", kind: 'choice', options: [{ value: 'false', label: 'Off', hint: 'Addresses are kept; nothing is sent.' }, { value: 'true', label: 'On', hint: 'Real addresses go to the real couriers.' }] },
  ] },
  { title: 'Cash on delivery', rules: [
    { key: 'cod_enabled', title: 'Cash on delivery', says: 'Whether couriers may collect cash.', kind: 'choice', options: [{ value: 'false', label: 'Off' }, { value: 'true', label: 'On' }] },
    { key: 'cod_limit_paise', title: 'Most cash for one parcel', says: 'A parcel above this needs to be paid before.', kind: 'money', empty: 'No limit' },
  ] },
];
const ALL = GROUPS.flatMap((g) => g.rules);

const shown = (r: Rule, v: unknown): string => (v === null ? r.empty ?? '—' : r.kind === 'money' ? paise(Number(v)) : r.kind === 'number' ? `${v}%` : r.options!.find((o) => o.value === String(v))?.label ?? String(v));

function edit(r: Rule, now: MoneySettings, done: () => void): void {
  const v = now[r.key];
  const def: FormDef = {
    title: r.title,
    intro: `${r.says}${r.key === 'margin_paise' || r.key === 'gst_percent' ? ' New parcels only.' : ''}`,
    fields: [{ name: 'v', label: r.kind === 'number' ? 'Percent' : r.kind === 'money' ? 'Amount' : 'Choose', kind: r.kind, options: r.options, optional: !!r.empty, hint: r.empty ? `Empty: ${r.empty.toLowerCase()}.` : undefined, value: v === null ? '' : r.kind === 'money' ? String(Number(v) / 100) : String(v) }],
    submit: 'Save',
    save: async (values, money) => {
      const value = r.kind === 'money' ? (values.v ? money.v : null) : r.kind === 'number' ? Number(values.v) : values.v === 'true' ? true : values.v === 'false' ? false : values.v;
      // Switching registration on sends real addresses to the real couriers, which cannot take them back: asked first.
      if (r.key === 'store_registration' && value === true && !now.store_registration
        && !(await ask('Send real addresses to the couriers?', { yes: 'Yes, switch on', danger: true,
          detail: "From now on every shop's store and boutique's address goes to Shiprocket and iThink by itself, with nobody approving it. The couriers keep an address for good: it can be replaced, not taken back." }))) {
        return 'Left off. Nothing was sent.';
      }
      await saveSettings({ [r.key]: value });
      return 'Saved.';
    },
  };
  openForm(def, done);
}

export function renderSettingsPage(): HTMLElement {
  const view = live(async () => {
    const [{ settings, history, margin_rules }, { wallets }] = await Promise.all([getSettings(), listWallets()]);
    const name = new Map(wallets.map((w) => [w.wallet_id, walletName(w)]));
    const done = () => void view.reload();
    const everyone = margin_rules.filter((m) => m.wallet_id === null && new Date(m.starts_at) <= new Date()).sort((a, b) => b.starts_at.localeCompare(a.starts_at) || b.id - a.id)[0];
    const later = (iso: string) => new Date(iso) > new Date();
    return [
      ...GROUPS.flatMap((g) => [h('h2', {}, g.title), rows(g.rules.map((r) => row({
        title: r.title, sub: r.says, side: r.key === 'margin_paise' && everyone ? paise(everyone.margin_paise) : shown(r, settings[r.key]),
        // A margin rule for everyone is stronger than the setting, so once there is one, the next is a rule too.
        onOpen: ownerOnly(() => () => (r.key === 'margin_paise' && everyone ? openMargin('', everyone.margin_paise) : edit(r, settings, done))) ?? undefined,
      })), '')]),
      h('div', { class: 'card-header' }, h('h2', {}, 'Other margins'), ownerOnly(() => button('Add', { small: true, variant: 'secondary', icon: 'plus', onClick: () => openMargin('', settings.margin_paise) }))),
      rows(margin_rules.map((m) => row({ title: m.wallet_id === null ? 'Every client' : name.get(m.wallet_id) ?? `Wallet ${m.wallet_id}`, sub: `${later(m.starts_at) ? 'From' : 'Since'} ${when(m.starts_at)}, by ${m.by}`, side: paise(m.margin_paise) })), 'No client has its own margin.'),
      h('h2', {}, 'What was changed'),
      rows(history.slice(0, 15).map((x) => { const r = ALL.find((a) => a.key === x.name); return row({ title: r?.title ?? x.name, sub: `${when(x.created_at)}, by ${x.by}`, side: r ? shown(r, x.value) : String(x.value) }); }), 'Nothing yet: these are the starting values.'),
    ];

    function openMargin(wallet: string, value: number): void {
      openForm({
        title: 'A margin',
        intro: "A client's own margin is stronger than the one for everyone. New parcels only.",
        fields: [
          { name: 'for', label: 'For', kind: 'list', value: wallet, options: [{ value: 'all', label: 'Every client' }, ...wallets.map((w) => ({ value: String(w.wallet_id), label: walletName(w) }))] },
          { name: 'margin', label: 'Margin', kind: 'money', value: String(value / 100) },
          { name: 'day', label: 'From', kind: 'date', optional: true, hint: 'Empty: from now.' },
        ],
        submit: 'Save',
        save: async (v, m) => {
          await addMargin(v.for === 'all' ? null : Number(v.for), m.margin, v.day ? `${v.day}T00:00:00+05:30` : undefined);
          return 'Saved.';
        },
      }, done);
    }
  });
  return h('div', { class: 'page' }, h('header', { class: 'page-header' }, h('h1', {}, 'Settings')), view.el);
}
