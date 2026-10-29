// Shared by the ithink_<topic>_app pages.

export interface AwbResult {
  key: string;
  success: boolean;
  remark: string | null;
  reference: string | null;
}

export interface MessageResult {
  success: boolean;
  message: string;
}

export interface Product {
  name: string | null;
  sku: string | null;
  quantity: number | null;
  price: number | null;
  discount: number | null;
  tax_rate: number | null;
  hsn_code: string | null;
}

const pad = (n: number) => String(n).padStart(2, '0');

// YYYY-MM-DD in local time (inputs of type="date" use this format).
export const isoDate = (d: Date) => `${d.getFullYear()}-${pad(d.getMonth() + 1)}-${pad(d.getDate())}`;
export const daysAgo = (days: number) => isoDate(new Date(Date.now() - days * 86_400_000));

// "a, b c" -> ["a", "b", "c"]
export const splitList = (text: string) => [...new Set(text.split(/[\s,]+/).filter(Boolean))];
