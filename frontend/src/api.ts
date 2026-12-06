const API_URL = import.meta.env.VITE_API_URL ?? "http://127.0.0.1:8000/api/v1";
const TOKEN_KEY = "rentsoko_access_token";

export type UserRole = "admin" | "landlord" | "agency" | "tenant";
export type User = { id: string; email: string; role: UserRole };
export type Row = Record<string, unknown> & { id: string };
export type Dashboard = {
  properties: number;
  units: number;
  active_tenants: number;
  rent_collected: number;
  currency: string;
  recent_payments: Row[];
  payment_summary: { status: string; count: number; amount: number }[];
  tenant_rent_accounts: {
    lease_id: string;
    property_name: string;
    unit_number: string;
    monthly_rent: number;
    rent_due_day: number;
    rent_due_date: string | null;
    charges_to_date: number;
    paid_to_date: number;
    balance: number;
    credit: number;
    status: string;
  }[];
};

export function getToken() {
  return localStorage.getItem(TOKEN_KEY);
}

export function setToken(token: string | null) {
  if (token) localStorage.setItem(TOKEN_KEY, token);
  else localStorage.removeItem(TOKEN_KEY);
}

export async function api<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  headers.set("Content-Type", "application/json");
  const token = getToken();
  if (token) headers.set("Authorization", `Bearer ${token}`);

  const response = await fetch(`${API_URL}${path}`, { ...init, headers });
  if (!response.ok) {
    const body = await response.json().catch(() => null);
    throw new Error(body?.detail ?? `Request failed (${response.status}).`);
  }
  if (response.status === 204) return undefined as T;
  return response.json() as Promise<T>;
}
