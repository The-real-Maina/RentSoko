import type { UserRole } from "./api";

export type Field = {
  name: string;
  label: string;
  type?: "text" | "email" | "password" | "number" | "date" | "datetime-local" | "select";
  required?: boolean;
  resource?: string;
  options?: { label: string; value: string }[];
  editable?: boolean;
  step?: string;
  min?: number;
  max?: number;
};

export type Resource = {
  title: string;
  singular: string;
  description: string;
  icon: string;
  roles: UserRole[];
  createRoles: UserRole[];
  fields: Field[];
  columns: { key: string; label: string; money?: boolean; date?: boolean; status?: boolean }[];
};

export const resources: Record<string, Resource> = {
  landlords: {
    title: "Landlords", singular: "landlord", description: "Landlord accounts and contact details.", icon: "users",
    roles: ["admin", "landlord"], createRoles: ["admin"],
    fields: [
      { name: "name", label: "Full name", required: true, editable: true },
      { name: "email", label: "Email address", type: "email", required: true },
      { name: "phone", label: "Phone number", required: true, editable: true },
      { name: "password", label: "Temporary password", type: "password", required: true },
    ],
    columns: [{ key: "name", label: "LANDLORD" }, { key: "email", label: "EMAIL" }, { key: "phone", label: "PHONE" }],
  },
  agencies: {
    title: "Agencies", singular: "agency", description: "Agencies collecting rent for landlords.", icon: "building",
    roles: ["admin", "agency"], createRoles: ["admin"],
    fields: [
      { name: "name", label: "Agency name", required: true, editable: true },
      { name: "email", label: "Email address", type: "email", required: true },
      { name: "phone", label: "Phone number", required: true, editable: true },
      { name: "password", label: "Temporary password", type: "password", required: true },
    ],
    columns: [{ key: "name", label: "AGENCY" }, { key: "email", label: "EMAIL" }, { key: "phone", label: "PHONE" }],
  },
  properties: {
    title: "Properties", singular: "property", description: "Buildings and rental locations.", icon: "home",
    roles: ["admin", "landlord", "agency"], createRoles: ["admin", "landlord"],
    fields: [
      { name: "landlord_id", label: "Landlord", type: "select", resource: "landlords", required: true },
      { name: "name", label: "Property name", required: true, editable: true },
      { name: "address", label: "Street address", required: true, editable: true },
      { name: "county", label: "County", required: true, editable: true },
    ],
    columns: [{ key: "name", label: "PROPERTY" }, { key: "address", label: "ADDRESS" }, { key: "county", label: "COUNTY" }, { key: "landlord_name", label: "LANDLORD" }],
  },
  units: {
    title: "Rental units", singular: "unit", description: "Unit occupancy, rent and management.", icon: "grid",
    roles: ["admin", "landlord", "agency", "tenant"], createRoles: ["admin", "landlord"],
    fields: [
      { name: "property_id", label: "Property", type: "select", resource: "properties", required: true },
      { name: "unit_number", label: "Unit number", required: true, editable: true },
      { name: "bedrooms", label: "Bedrooms", type: "number", min: 0, required: true },
      { name: "rent_amount", label: "Monthly rent (KES)", type: "number", min: 1, step: "0.01", required: true },
      { name: "status", label: "Status", type: "select", options: [{ label: "Vacant", value: "vacant" }, { label: "Occupied", value: "occupied" }, { label: "Maintenance", value: "maintenance" }], required: true, editable: true },
    ],
    columns: [{ key: "property_name", label: "PROPERTY" }, { key: "unit_number", label: "UNIT" }, { key: "landlord_name", label: "LANDLORD" }, { key: "agency_name", label: "AGENCY" }, { key: "tenant_name", label: "TENANT" }, { key: "rent_amount", label: "MONTHLY RENT", money: true }, { key: "status", label: "STATUS", status: true }],
  },
  agreements: {
    title: "Management agreements", singular: "agreement", description: "Agency appointments and commission rates are recorded per unit.", icon: "handshake",
    roles: ["admin", "landlord", "agency"], createRoles: ["admin"],
    fields: [
      { name: "unit_id", label: "Rental unit", type: "select", resource: "units", required: true },
      { name: "agency_id", label: "Agency", type: "select", resource: "agencies", required: true },
      { name: "commission_rate", label: "Commission (%)", type: "number", min: 0, max: 100, step: "0.01", required: true, editable: true },
      { name: "start_date", label: "Start date", type: "date", required: true },
      { name: "end_date", label: "End date", type: "date", editable: true },
    ],
    columns: [{ key: "unit_number", label: "UNIT" }, { key: "property_name", label: "PROPERTY" }, { key: "landlord_name", label: "LANDLORD" }, { key: "agency_name", label: "AGENCY" }, { key: "commission_rate", label: "COMMISSION" }, { key: "start_date", label: "STARTS", date: true }, { key: "end_date", label: "ENDS", date: true }],
  },
  tenants: {
    title: "Tenants", singular: "tenant", description: "Tenant profiles and secure sign-in accounts.", icon: "user",
    roles: ["admin", "tenant"], createRoles: ["admin"],
    fields: [
      { name: "name", label: "Full name", required: true, editable: true },
      { name: "email", label: "Email address", type: "email", required: true },
      { name: "phone", label: "Phone number", required: true, editable: true },
      { name: "password", label: "Temporary password", type: "password", required: true },
    ],
    columns: [{ key: "name", label: "TENANT" }, { key: "email", label: "EMAIL" }, { key: "phone", label: "PHONE" }],
  },
  leases: {
    title: "Leases", singular: "lease", description: "Active tenancies and agreed monthly rent.", icon: "file",
    roles: ["admin", "landlord", "agency", "tenant"], createRoles: ["admin"],
    fields: [
      { name: "tenant_id", label: "Tenant", type: "select", resource: "tenants", required: true },
      { name: "unit_id", label: "Rental unit", type: "select", resource: "units", required: true },
      { name: "start_date", label: "Start date", type: "date", required: true },
      { name: "end_date", label: "End date" , type: "date", editable: true },
      { name: "monthly_rent", label: "Monthly rent (KES)", type: "number", min: 1, step: "0.01", required: true, editable: true },
      { name: "status", label: "Status", type: "select", options: [{ label: "Active", value: "active" }, { label: "Ended", value: "ended" }], required: true, editable: true },
    ],
    columns: [{ key: "tenant_name", label: "TENANT" }, { key: "property_name", label: "PROPERTY" }, { key: "unit_number", label: "UNIT" }, { key: "landlord_name", label: "LANDLORD" }, { key: "monthly_rent", label: "MONTHLY RENT", money: true }, { key: "start_date", label: "STARTS", date: true }, { key: "status", label: "STATUS", status: true }],
  },
  payments: {
    title: "Rent payments", singular: "payment", description: "Collections, agency commission and landlord remittances.", icon: "receipt",
    roles: ["landlord", "agency", "tenant"], createRoles: ["agency"],
    fields: [
      { name: "lease_id", label: "Active lease", type: "select", resource: "leases", required: true },
      { name: "amount", label: "Amount received (KES)", type: "number", min: 0.01, step: "0.01", required: true },
      { name: "paid_at", label: "Date and time received", type: "datetime-local", required: true },
      { name: "method", label: "Payment method", type: "select", options: [{ label: "M-Pesa", value: "mpesa" }, { label: "Bank transfer", value: "bank_transfer" }, { label: "Cash", value: "cash" }, { label: "Other", value: "other" }], required: true },
      { name: "reference", label: "M-Pesa / bank reference" },
    ],
    columns: [{ key: "tenant_name", label: "TENANT" }, { key: "property_name", label: "PROPERTY" }, { key: "unit_number", label: "UNIT" }, { key: "agency_name", label: "AGENCY" }, { key: "amount", label: "COLLECTED", money: true }, { key: "commission_amount", label: "COMMISSION", money: true }, { key: "landlord_amount", label: "LANDLORD NET", money: true }, { key: "paid_at", label: "DATE", date: true }, { key: "status", label: "STATUS", status: true }],
  },
};

export const navigation = [
  { key: "dashboard", label: "Overview", icon: "home", roles: ["admin", "landlord", "agency", "tenant"] },
  ...Object.entries(resources).map(([key, item]) => ({
    key,
    label: item.title,
    icon: item.icon,
    roles: item.roles,
  })),
  { key: "account", label: "Account security", icon: "shield", roles: ["admin", "landlord", "agency", "tenant"] },
];
