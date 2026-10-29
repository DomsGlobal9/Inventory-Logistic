export interface Remittance {
  remittance_id: string | null;
  remittance_date: string | null;
  cod_generated: number | null;
  bill_adjusted: number | null;
  refund_adjusted: number | null;
  transaction_charges: number | null;
  transaction_gst_charges: number | null;
  wallet_amount: number | null;
  advance_hold: number | null;
  cod_remitted: number | null;
}

export interface RemittanceList {
  date: string;
  total: number;
  remittances: Remittance[];
  message: string | null;
}

export interface RemittanceShipment {
  awb: string | null;
  order_no: string | null;
  amount: number | null;
  delivered_date: string | null;
}

export interface RemittanceDetails {
  date: string;
  total: number;
  total_amount: number;
  shipments: RemittanceShipment[];
  message: string | null;
}
