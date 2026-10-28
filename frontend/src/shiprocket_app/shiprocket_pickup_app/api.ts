import { http } from '../../core/http';
import type { AddPickupLocationRequest, AddPickupLocationResult, PickupLocationList } from './types';

const BASE = '/api/v1/shiprocket/pickup-locations';

export const listPickupLocations = () => http.get<PickupLocationList>(BASE);
export const addPickupLocation = (body: AddPickupLocationRequest) => http.post<AddPickupLocationResult>(BASE, body);
