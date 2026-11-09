// Backend URL. Override with VITE_API_BASE_URL in frontend/.env.local if the backend runs elsewhere.
export const API_BASE_URL: string = (import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8001').replace(/\/$/, '');

// One of the backend's LOGISTICS_API_KEYS, sent as X-API-Key. Put it in frontend/.env.local
// (git-ignored) as VITE_API_KEY. Anything VITE_* ends up in the built page, so use this
// admin screen only on your own machine, never as a public site.
export const API_KEY: string = import.meta.env.VITE_API_KEY ?? '';

// Highest price per item unit (₹) on every order form; matches MAX_ITEM_PRICE in src/config/order_config.py.
export const MAX_ITEM_PRICE = 1;
