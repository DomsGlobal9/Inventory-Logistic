import { http } from '../core/http';
import type { PincodeDetails, PincodeSource } from './types';

export const getPincodeDetails = (pincode: string, source: PincodeSource) =>
  http.get<PincodeDetails>(`/api/v1/postal-code/${encodeURIComponent(pincode)}`, { source });
