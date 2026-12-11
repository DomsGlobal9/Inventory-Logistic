// Who is signed in, for this browser tab only: closing the tab forgets it, and the server ends it after 12 hours.
import type { Person } from '../staff_app/types';

const TOKEN = 'logistics_sign_in';
const NOTICE = 'logistics_sign_in_notice';

let token = read(TOKEN);
let person: Person | null = null;

function read(key: string): string | null {
  try {
    return sessionStorage.getItem(key);
  } catch {
    return null; // private mode: the sign-in lasts until the page is reloaded
  }
}

function write(key: string, value: string | null): void {
  try {
    if (value === null) sessionStorage.removeItem(key);
    else sessionStorage.setItem(key, value);
  } catch {
    // Private mode, as above.
  }
}

export const session = {
  token: () => token,
  person: () => person,
  /** On a development server without keys nobody signs in, and everything is open. */
  isOwner: () => person === null || person.role === 'owner',
  start(newToken: string) {
    token = newToken;
    write(TOKEN, newToken);
  },
  setPerson(p: Person) {
    person = p;
  },
  /** Forget the sign-in and load the page afresh, so nothing of the last person stays on screen or in memory. */
  end(notice?: string) {
    token = person = null;
    write(TOKEN, null);
    write(NOTICE, notice ?? null);
    location.reload();
  },
  forget() {
    token = person = null;
    write(TOKEN, null);
  },
  takeNotice(): string | null {
    const notice = read(NOTICE);
    write(NOTICE, null);
    return notice;
  },
};
