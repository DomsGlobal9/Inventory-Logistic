import { http } from '../core/http';

export interface HealthStatus {
  status: string;
  service: string;
  version: string;
}

export const getHealth = () => http.get<HealthStatus>('/');
