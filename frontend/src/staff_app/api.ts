import { http } from '../core/http';
import type { Person, PersonWithPassword, Role, SignedIn, SignInState } from './types';

const BASE = '/api/v1/auth';

export const getSignInState = () => http.get<SignInState>(`${BASE}/state`);
export const signIn = (email: string, password: string) => http.post<SignedIn>(`${BASE}/login`, { email, password });
export const signOut = () => http.post(`${BASE}/logout`);
export const getMe = () => http.get<Person>(`${BASE}/me`);
export const changePassword = (current: string, next: string) => http.post<Person>(`${BASE}/password`, { current, new: next });

export const listPeople = () => http.get<Person[]>(`${BASE}/people`);
export const addPerson = (email: string, name: string, role: Role) => http.post<PersonWithPassword>(`${BASE}/people`, { email, name, role });
export const changePerson = (id: number, changes: Partial<Pick<Person, 'name' | 'role' | 'active'>>) => http.patch<Person>(`${BASE}/people/${id}`, changes);
export const resetPassword = (id: number) => http.post<PersonWithPassword>(`${BASE}/people/${id}/reset-password`);
