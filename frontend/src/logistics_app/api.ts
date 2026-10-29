import { http } from '../core/http';
import type { BookShipmentRequest, BookShipmentResult, QuoteQuery, QuoteResponse } from './types';

// One call, all delivery partners (Shiprocket, iThink, ...), cheapest first.
export const getQuotes = (query: QuoteQuery) => http.get<QuoteResponse>('/api/v1/logistics/quotes', query);

// Books the chosen quote with its partner (charged by that partner).
export const bookShipment = (body: BookShipmentRequest) => http.post<BookShipmentResult>('/api/v1/logistics/shipments', body);
