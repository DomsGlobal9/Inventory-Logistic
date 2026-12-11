import { h } from '../core/dom';
import { alertBox, button, errorText, field, iconButton, openModal, resultArea, withBusy } from '../core/components';
import { changePassword } from './api';
import type { Person } from './types';

const SHORTEST = 12;

/** A password box with a button that shows what was typed. */
export function passwordInput(name: string, autocomplete: string, attrs: Record<string, string | number | boolean> = {}): { el: HTMLElement; input: HTMLInputElement } {
  const input = h('input', { name, type: 'password', required: true, autocomplete, maxlength: 200, ...attrs });
  const show = iconButton('eye', 'Show password', {
    onClick: () => {
      const hidden = input.type === 'password';
      input.type = hidden ? 'text' : 'password';
      show.title = hidden ? 'Hide password' : 'Show password';
      show.setAttribute('aria-label', show.title);
      show.setAttribute('aria-pressed', String(hidden));
    },
  });
  return { el: h('div', { class: 'password' }, input, show), input };
}

/** `first`: the password in use was given to them, so they already typed it and it is not asked again. */
export function passwordForm(onDone: (person: Person) => void, first?: string): HTMLFormElement {
  const result = resultArea();
  const current = passwordInput('current', 'current-password');
  const next = passwordInput('next', 'new-password', { minlength: SHORTEST });
  const again = passwordInput('again', 'new-password');
  const submit = button('Save password', { type: 'submit' });
  const form = h(
    'form',
    { class: 'stack' },
    first === undefined ? field('Current password', current.el) : null,
    field('New password', next.el, `At least ${SHORTEST} letters. A few words together are easy to remember and hard to guess.`),
    field('New password again', again.el),
    result.el,
    h('div', { class: 'actions' }, submit),
  );
  form.noValidate = true;
  form.addEventListener('submit', (event) => {
    event.preventDefault();
    const say = (text: string, at: HTMLInputElement) => {
      result.show(alertBox('warning', text));
      at.focus();
    };
    if (first === undefined && !current.input.value) return say('Type your current password.', current.input);
    if (next.input.value.length < SHORTEST) return say(`The new password needs at least ${SHORTEST} letters.`, next.input);
    if (next.input.value !== again.input.value) return say('The two new passwords are not the same.', again.input);
    void withBusy(submit, async () => {
      try {
        onDone(await changePassword(first ?? current.input.value, next.input.value));
      } catch (error) {
        result.show(alertBox('error', errorText(error)));
      }
    });
  });
  return form;
}

export function openPasswordChange(): void {
  openModal(
    'Change password',
    (close) => {
      const area = resultArea();
      area.show(
        passwordForm(() =>
          area.show(alertBox('success', 'Your password is changed. Anywhere else you were signed in, you are signed out.'), h('div', { class: 'actions' }, button('Done', { onClick: close }))),
        ),
      );
      return area.el;
    },
    'md',
  );
}
