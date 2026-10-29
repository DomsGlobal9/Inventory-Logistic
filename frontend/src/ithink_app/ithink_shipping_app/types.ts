import type { AwbResult } from '../ithink_types';

export type DocumentType = 'label' | 'manifest' | 'invoice';

export interface DocumentResult {
  document: DocumentType;
  awb_count: number;
  file_url: string;
}

export interface NdrAction {
  awb_number: string;
  action: 'reattempt' | 'rto';
  reattempt_date?: string;
  reattempt_time?: string;
  mobile?: string;
  address?: string;
  address_type?: 'home' | 'office';
  rto_remark?: string;
}

export interface NdrResult {
  success: boolean;
  message: string;
  results: AwbResult[];
}
