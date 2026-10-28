export interface ShiprocketAuthStatus {
  authenticated: boolean;
  email: string | null;
  company_id: string | null;
  issued_at: string | null;
  expires_at: string | null;
  refresh_after: string | null;
  message: string;
}

export interface ShiprocketLogoutResult {
  logged_out: boolean;
  message: string;
}
