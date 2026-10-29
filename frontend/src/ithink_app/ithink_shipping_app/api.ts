import { http, type Query } from '../../core/http';
import type { DocumentResult, DocumentType, NdrAction, NdrResult } from './types';

export const getDocument = (document: DocumentType, awbNumbers: string[], options: Query = {}) =>
  http.get<DocumentResult>(`/api/v1/ithink/shipping/${document}`, { awb_numbers: awbNumbers.join(','), ...options });
export const addNdrActions = (shipments: NdrAction[]) => http.post<NdrResult>('/api/v1/ithink/ndr', { shipments });
