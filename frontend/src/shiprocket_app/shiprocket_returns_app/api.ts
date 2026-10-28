import { http } from '../../core/http';
import type { CreateReturnRequest, CreateReturnResult, ReturnList } from './types';

const BASE = '/api/v1/shiprocket/returns';

export const listReturns = (page: number, perPage = 10) => http.get<ReturnList>(BASE, { page, per_page: perPage });
export const createReturn = (body: CreateReturnRequest) => http.post<CreateReturnResult>(BASE, body);
