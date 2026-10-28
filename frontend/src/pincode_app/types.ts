export type PincodeSource = 'internal' | 'external';

export interface PostOffice {
  name: string;
  branch_type: string | null;
  delivery_status: string | null;
  district: string | null;
  division: string | null;
  state: string | null;
  pincode: string | null;
}

export interface PincodeDetails {
  pincode: string;
  state: string | null;
  district: string | null;
  country: string | null;
  block: string | null;
  blocks: string[] | null;
  districts: string[] | null;
  total_offices: number | null;
  post_offices: PostOffice[] | null;
  message: string | null;
  source: PincodeSource;
}
