import { http } from '../../core/http';
import type { ServiceabilityQuery, ServiceabilityResult } from './types';

export const checkServiceability = (query: ServiceabilityQuery) =>
  http.get<ServiceabilityResult>('/api/v1/shiprocket/serviceability', query);
