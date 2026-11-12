// Razorpay Checkout (https://checkout.razorpay.com/v1/checkout.js), loaded the first time it is needed.
// Resolves with what Checkout's handler receives; rejects when the window is closed or the payment fails.
import type { CheckoutOptions, CheckoutSuccess } from './types';

const SCRIPT = 'https://checkout.razorpay.com/v1/checkout.js';

interface RazorpayInstance {
  open(): void;
  on(event: 'payment.failed', handler: (response: { error?: { description?: string; reason?: string } }) => void): void;
}
type RazorpayConstructor = new (options: Record<string, unknown>) => RazorpayInstance;

export class CheckoutClosed extends Error {}

let loading: Promise<RazorpayConstructor> | null = null;

function loadScript(): Promise<RazorpayConstructor> {
  const existing = (window as unknown as { Razorpay?: RazorpayConstructor }).Razorpay;
  if (existing) return Promise.resolve(existing);
  loading ??= new Promise((resolve, reject) => {
    const script = document.createElement('script');
    script.src = SCRIPT;
    script.async = true;
    script.onload = () => {
      const loaded = (window as unknown as { Razorpay?: RazorpayConstructor }).Razorpay;
      if (loaded) resolve(loaded);
      else reject(new Error('Razorpay Checkout did not load'));
    };
    script.onerror = () => {
      loading = null;
      reject(new Error('Could not load Razorpay Checkout: check the internet connection'));
    };
    document.head.append(script);
  });
  return loading;
}

export async function payWithCheckout(options: CheckoutOptions, prefill: { name?: string } = {}): Promise<CheckoutSuccess> {
  const Razorpay = await loadScript();
  return new Promise((resolve, reject) => {
    let settled = false;
    const checkout = new Razorpay({
      key: options.key_id,
      order_id: options.order_id,
      amount: options.amount,
      currency: options.currency,
      name: options.name,
      description: `${options.description} · ${options.receipt}`,
      prefill,
      notes: { receipt: options.receipt },
      handler: (response: CheckoutSuccess) => {
        settled = true;
        resolve(response);
      },
      modal: {
        ondismiss: () => {
          if (!settled) reject(new CheckoutClosed('The payment window was closed before paying.'));
        },
      },
    });
    checkout.on('payment.failed', (response) => {
      // Checkout stays open so the person can try again; this only reports the failed attempt.
      console.warn('Razorpay payment attempt failed:', response.error?.description ?? response.error?.reason);
    });
    checkout.open();
  });
}
