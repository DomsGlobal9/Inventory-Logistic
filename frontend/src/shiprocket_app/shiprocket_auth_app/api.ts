import { http } from '../../core/http';
import type { ShiprocketAuthStatus, ShiprocketLogoutResult } from './types';

const BASE = '/api/v1/shiprocket/auth';

export const getAuthStatus = () => http.get<ShiprocketAuthStatus>(`${BASE}/status`);
export const login = () => http.post<ShiprocketAuthStatus>(`${BASE}/login`);
export const logout = () => http.post<ShiprocketLogoutResult>(`${BASE}/logout`);
