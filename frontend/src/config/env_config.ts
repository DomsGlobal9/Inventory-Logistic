// Backend URL. Override with VITE_API_BASE_URL in frontend/.env.local if the backend runs elsewhere.
export const API_BASE_URL: string = (import.meta.env.VITE_API_BASE_URL ?? 'http://127.0.0.1:8001').replace(/\/$/, '');

// No key belongs here: anything VITE_* ends up in the built page, where everyone can read it.
// People sign in instead (staff_app).

// Highest price per item unit (₹) on every order form; matches MAX_ITEM_PRICE in src/config/order_config.py.
export const MAX_ITEM_PRICE = 1;
