import { formValues, h } from '../core/dom';
import { alertBox, badge, button, editButton, errorBox, field, formatDate, iconButton, openModal, page, panel, resultArea, table, withBusy } from '../core/components';
import { session } from '../core/session';
import { addPerson, changePerson, listPeople, resetPassword } from './api';
import type { Person, PersonWithPassword, Role } from './types';

const ROLES: Record<Role, { name: string; does: string }> = {
  staff: { name: 'Staff', does: 'Daily work. Sees wallets, cannot change money.' },
  owner: { name: 'Owner', does: 'Everything: wallet money, settings and people.' },
};

function roleChoice(start: Role): { el: HTMLElement; value: () => Role } {
  let role = start;
  const does = h('small', {});
  const buttons = (Object.keys(ROLES) as Role[]).map((r) => {
    const b = h('button', { type: 'button', class: 'segment' }, ROLES[r].name);
    b.addEventListener('click', () => pick(r));
    return { r, b };
  });
  const pick = (r: Role) => {
    role = r;
    does.textContent = ROLES[r].does;
    buttons.forEach((x) => x.b.setAttribute('aria-pressed', String(x.r === r)));
  };
  pick(start);
  return {
    el: h('div', { class: 'field' }, h('span', {}, 'May do'), h('div', {}, h('div', { class: 'segmented', role: 'group', 'aria-label': 'May do' }, ...buttons.map((x) => x.b))), does),
    value: () => role,
  };
}

/** The temporary password is in this popup and nowhere else. */
function showPassword(made: PersonWithPassword): HTMLElement {
  const copied = resultArea();
  const copy = button('Copy', {
    variant: 'secondary',
    onClick: () =>
      void navigator.clipboard.writeText(made.temporary_password).then(
        () => copied.show(alertBox('success', 'Copied.')),
        () => copied.show(alertBox('warning', 'Could not copy. Select the password and copy it yourself.')),
      ),
  });
  return h(
    'div',
    { class: 'stack' },
    h('p', { class: 'muted' }, `Give this password to ${made.person.name}. It is shown only now. At the first sign-in they choose their own.`),
    h('div', { class: 'actions' }, h('code', { class: 'one-time' }, made.temporary_password), copy),
    h('p', { class: 'muted' }, `They sign in as ${made.person.email}.`),
    copied.el,
  );
}

function openAdd(onChange: () => void): void {
  openModal(
    'Add a person',
    () => {
      const area = resultArea();
      const result = resultArea();
      const role = roleChoice('staff');
      const submit = button('Add', { type: 'submit' });
      const form = h(
        'form',
        { class: 'stack' },
        field('Name', h('input', { name: 'name', required: true, maxlength: 100, autocomplete: 'off' })),
        field('Email', h('input', { name: 'email', type: 'email', required: true, maxlength: 200, autocomplete: 'off' })),
        role.el,
        result.el,
        h('div', { class: 'actions' }, submit),
      );
      form.addEventListener('submit', (event) => {
        event.preventDefault();
        const v = formValues(form);
        void withBusy(submit, async () => {
          try {
            area.show(showPassword(await addPerson(v.email, v.name, role.value())));
            onChange();
          } catch (error) {
            result.error(error);
          }
        });
      });
      area.show(form);
      return area.el;
    },
    'md',
  );
}

function openEdit(person: Person, onChange: () => void): void {
  const me = session.person()?.id === person.id;
  openModal(
    person.name,
    (close) => {
      const area = resultArea();
      const result = resultArea();
      const role = roleChoice(person.role);
      const submit = button('Save', { type: 'submit' });
      const form = h('form', { class: 'stack' }, field('Name', h('input', { name: 'name', required: true, maxlength: 100, value: person.name })), me ? null : role.el,
        h('div', { class: 'actions' }, submit));
      const act = (b: HTMLButtonElement, work: () => Promise<void>) =>
        void withBusy(b, async () => {
          try {
            await work();
            onChange();
          } catch (error) {
            result.error(error);
          }
        });
      form.addEventListener('submit', (event) => {
        event.preventDefault();
        act(submit, async () => {
          await changePerson(person.id, { name: formValues(form).name, ...(me ? {} : { role: role.value() }) });
          close();
        });
      });
      // Anything that puts someone out is asked twice: the button becomes the question.
      const askTwice = (label: string, sure: string, work: () => Promise<void>) => {
        let asked = false;
        const b = button(label, {
          variant: 'danger',
          onClick: () => {
            if (asked) return act(b, work);
            asked = true;
            b.replaceChildren(sure);
          },
        });
        return b;
      };
      area.show(
        form,
        me
          ? h('p', { class: 'muted' }, 'This is you. Another owner can change your rights; change your password from your name in the menu.')
          : h(
              'div',
              { class: 'actions' },
              person.active ? askTwice('New password', 'Sure? Their password stops working now', async () => area.show(showPassword(await resetPassword(person.id)))) : null,
              person.active
                ? askTwice('Switch off', `Sure? ${person.name} is signed out now`, async () => {
                    await changePerson(person.id, { active: false });
                    close();
                  })
                : button('Switch on again', { variant: 'secondary', onClick: (b) => act(b, async () => { await changePerson(person.id, { active: true }); close(); }) }),
            ),
        result.el,
      );
      return area.el;
    },
    'md',
  );
}

export function renderPeoplePage(): HTMLElement {
  const list = resultArea();
  const load = async () => {
    try {
      const people = await listPeople();
      list.show(
        table<Person>(
          [
            { label: 'Person', value: (p) => h('div', {}, h('strong', {}, p.name), h('div', { class: 'muted' }, p.email)) },
            { label: 'May do', value: (p) => ROLES[p.role].name },
            { label: 'Account', value: (p) => (!p.active ? badge('Switched off', 'off') : p.must_change_password ? badge('Has not chosen a password') : badge('On', 'ok')) },
            { label: 'Last sign-in', value: (p) => (p.last_sign_in_at ? formatDate(p.last_sign_in_at) : 'Never') },
            { label: '', value: (p) => editButton(() => openEdit(p, () => void load())) },
          ],
          people,
        ),
      );
    } catch (error) {
      list.show(errorBox(error));
    }
  };
  list.loading();
  void load();
  return page('People', panel('Who may sign in', [button('Add a person', { icon: 'plus', onClick: () => openAdd(() => void load()) }), iconButton('refresh', 'Refresh', { onClick: () => void load() })], list.el));
}
