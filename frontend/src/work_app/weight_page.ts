// Couriers that weighed more than was packed. A client can say it is wrong; staff take it up and decide here.
import { h } from '../core/dom';
import { badge, button, openModal } from '../core/components';
import { choice, openForm, paise, row, rows, when } from '../core/ui';
import { changed, live, ownerOnly } from './shared';
import { decideWeight, listWeights } from './api';
import type { Weight, WeightState } from './types';

const STATES: Record<WeightState, () => HTMLElement> = { CHARGED: () => badge('Charged'), DISPUTED: () => badge('To decide', 'warn'), WON: () => badge('Given back', 'ok'), LOST: () => badge('Stays charged', 'off') };
const kilos = (w: Weight) => `${w.packed_kg ? `Packed ${w.packed_kg} kg, ` : ''}weighed ${w.charged_kg} kg`;

function openWeight(w: Weight, done: () => void): void {
  openModal(`Extra weight: ${paise(w.amount_paise)}`, (close) => h('div', { class: 'stack' },
    h('dl', { class: 'kv' }, h('dt', {}, 'State'), h('dd', {}, STATES[w.state]()), h('dt', {}, w.ref_kind === 'parcel' ? 'Parcel' : 'Order'), h('dd', {}, w.ref_name ?? w.ref_id), h('dt', {}, 'Weight'), h('dd', {}, kilos(w)), h('dt', {}, 'Charged'), h('dd', {}, when(w.created_at)), h('dt', {}, 'The client says'), h('dd', {}, w.dispute_note ?? '—')),
    h('div', { class: 'modal-actions' },
      w.state === 'DISPUTED' ? ownerOnly(() => button('Decide', { onClick: () => {
        close();
        openForm({
          title: 'Who was right?', intro: 'Ask the courier first, with the photo.',
          fields: [{ name: 'won', label: 'The courier says', kind: 'choice', options: [{ value: 'yes', label: 'The client is right', hint: `${paise(w.amount_paise)} goes back into the wallet.` }, { value: 'no', label: 'The weight is right', hint: 'The charge stays.' }] }, { name: 'note', label: 'Note for the client', optional: true }],
          submit: 'Save', save: async (v) => { await decideWeight(w.id, v.won === 'yes', v.note || undefined); return 'Saved.'; },
        }, done);
      } })) : null,
      w.proof_url ? h('a', { class: 'btn btn-secondary', href: w.proof_url, target: '_blank', rel: 'noopener noreferrer' }, "See the courier's photo") : null)), 'sm');
}

export function renderWeightPage(): HTMLElement {
  let state: WeightState | '' = 'DISPUTED';
  const view = live(async () => [rows((await listWeights(state || undefined)).map((w) => row({ title: `${w.ref_kind === 'parcel' ? 'Parcel' : 'Order'} ${w.ref_name ?? w.ref_id}`, sub: `${kilos(w)}. ${when(w.created_at)}`, side: paise(w.amount_paise), sideSub: STATES[w.state](), onOpen: () => openWeight(w, () => { void view.reload(); changed(); }) })),
    state === 'DISPUTED' ? 'Nothing to decide.' : 'No extra weight has been charged.')]);
  const filter = choice([{ value: 'DISPUTED', label: 'To decide' }, { value: '', label: 'All' }], state, 'Show', (v) => { state = v as WeightState; void view.reload(); });
  return h('div', { class: 'stack' }, filter.el, view.el);
}
