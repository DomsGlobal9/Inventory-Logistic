export type Role = 'owner' | 'staff';

export interface Person {
  id: number;
  email: string;
  name: string;
  role: Role;
  active: boolean;
  must_change_password: boolean;
  created_by: string | null;
  created_at: string;
  last_sign_in_at: string | null;
}

export interface SignInState {
  sign_in_required: boolean; // false only on a development server without keys
  ready: boolean; // there is at least one account
}

export interface SignedIn {
  token: string;
  expires_at: string;
  person: Person;
}

export interface PersonWithPassword {
  person: Person;
  temporary_password: string;
}
