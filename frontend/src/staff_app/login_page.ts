import { formValues, h } from '../core/dom';
import { alertBox, button, errorText, field, resultArea, withBusy } from '../core/components';
import { ApiError } from '../core/http';
import { session } from '../core/session';
import { signIn } from './api';
import { passwordForm, passwordInput } from './password_form';
import type { Person } from './types';

function frame(title: string, intro: string, ...children: (HTMLElement | null)[]): HTMLElement {
  return h(
    'main',
    { class: 'gate' },
    h('p', { class: 'brand' }, 'Scaleezy ', h('span', {}, 'Logistics')),
    h('section', { class: 'card gate-card' }, h('div', {}, h('h1', {}, title), h('p', { class: 'muted' }, intro)), ...children),
  );
}

/** After a sign-in with a password we gave them. `typed` is missing when the page was reloaded in between. */
export function renderFirstPassword(person: Person, onDone: (person: Person) => void, typed?: string): HTMLElement {
  return frame(`Welcome, ${person.name}`, 'Choose your own password. The one you were given stops working.', passwordForm(onDone, typed),
    button('Sign out', { variant: 'ghost', icon: 'logOut', onClick: () => session.end() }));
}

export function renderLogin(ready: boolean, onSignedIn: (person: Person, typed: string) => void): HTMLElement {
  const result = resultArea();
  const notice = session.takeNotice();
  if (!ready) result.show(alertBox('warning', 'No account exists yet. Set STAFF_FIRST_EMAIL and STAFF_FIRST_PASSWORD on the server and restart it.'));
  else if (notice) result.show(alertBox('info', notice));

  const password = passwordInput('password', 'current-password');
  const submit = button('Sign in', { type: 'submit', icon: 'logIn' });
  const form = h(
    'form',
    { class: 'stack' },
    field('Email', h('input', { name: 'email', type: 'email', required: true, autocomplete: 'username', maxlength: 200, autofocus: true })),
    field('Password', password.el),
    result.el,
    submit,
    h('p', { class: 'muted gate-hint' }, 'Forgot your password? An owner can give you a new one on the People page.'),
  );
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const { email } = formValues(form);
    const typed = password.input.value; // not trimmed: a space can be part of a password
    void withBusy(submit, async () => {
      try {
        const answer = await signIn(email, typed);
        session.start(answer.token);
        onSignedIn(answer.person, typed);
      } catch (error) {
        session.forget();
        result.show(alertBox('error', error instanceof ApiError && error.status ? error.message : errorText(error)));
        password.input.select();
      }
    });
  });
  return frame('Sign in', 'For ScaleEzy staff.', form);
}
