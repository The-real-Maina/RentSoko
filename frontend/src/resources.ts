import type { UserRole } from "./api";

export type Field = {
  name: string;
  label: string;
  type?: "text" | "email" | "password" | "tel" | "number" | "date" | "datetime-local" | "select" | "textarea";
  required?: boolean;
  resource?: string;
  options?: { label: string; value: string }[];
  editable?: boolean;
  step?: string;
  defaultValue?: string;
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
  columns: { key: string; label: string; money?: boolean; date?: boolean; dateTime?: boolean; status?: boolean }[];
};

export const resources: Record<string, Resource> = {
  landlords: {
    title: "Landlords", singular: "landlord", description: "Landlord accounts and contact details.", icon: "users",
    roles: ["admin"], createRoles: ["admin"],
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
    roles: ["admin", "landlord"], createRoles: ["admin"],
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
    roles: ["admin", "landlord", "agency", "tenant"], createRoles: ["admin", "landlord"],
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
    title: "Management agreements", singular: "agreement", description: "Request an agency for each unit. The agency proposes its commission, then you approve it.", icon: "handshake",
    roles: ["admin", "landlord", "agency"], createRoles: ["admin", "landlord"],
    fields: [
      { name: "unit_id", label: "Rental unit", type: "select", resource: "units", required: true },
      { name: "agency_id", label: "Agency", type: "select", resource: "agencies", required: true },
      { name: "commission_rate", label: "Commission (%)", type: "number", min: 0, max: 100, step: "0.01", required: true, editable: true },
      { name: "start_date", label: "Start date", type: "date", required: true },
      { name: "end_date", label: "End date", type: "date", editable: true },
    ],
    columns: [{ key: "unit_number", label: "UNIT" }, { key: "property_name", label: "PROPERTY" }, { key: "landlord_name", label: "LANDLORD" }, { key: "agency_name", label: "AGENCY" }, { key: "commission_rate", label: "COMMISSION" }, { key: "status", label: "STATUS", status: true }, { key: "start_date", label: "STARTS", date: true }, { key: "end_date", label: "ENDS", date: true }],
  },
  tenants: {
    title: "Tenants", singular: "tenant", description: "Tenant profiles and secure sign-in accounts.", icon: "user",
    roles: ["admin"], createRoles: ["admin"],
    fields: [
      { name: "name", label: "Full name", required: true, editable: true },
      { name: "email", label: "Email address", type: "email", required: true },
      { name: "phone", label: "Phone number", required: true, editable: true },
      { name: "password", label: "Temporary password", type: "password", required: true },
    ],
    columns: [{ key: "name", label: "TENANT" }, { key: "email", label: "EMAIL" }, { key: "phone", label: "PHONE" }],
  },
  leases: {
    title: "Leases", singular: "lease", description: "Confirm the tenants renting units under your management.", icon: "file",
    roles: ["admin", "landlord", "agency", "tenant"], createRoles: ["admin", "agency"],
    fields: [
      { name: "tenant_id", label: "Tenant", type: "select", resource: "tenants", required: true },
      { name: "unit_id", label: "Rental unit", type: "select", resource: "units", required: true },
      { name: "start_date", label: "Start date", type: "date", required: true },
      { name: "end_date", label: "End date" , type: "date", editable: true },
      { name: "monthly_rent", label: "Monthly rent (KES)", type: "number", min: 1, step: "0.01", required: true, editable: true },
      { name: "rent_due_day", label: "Rent due day each month (1-31)", type: "number", min: 1, max: 31, required: true, defaultValue: "1", editable: true },
      { name: "status", label: "Status", type: "select", options: [{ label: "Active", value: "active" }, { label: "Ended", value: "ended" }], required: true, editable: true },
    ],
    columns: [{ key: "tenant_name", label: "TENANT" }, { key: "property_name", label: "PROPERTY" }, { key: "unit_number", label: "UNIT" }, { key: "landlord_name", label: "LANDLORD" }, { key: "monthly_rent", label: "MONTHLY RENT", money: true }, { key: "rent_due_day", label: "DUE DAY" }, { key: "start_date", label: "STARTS", date: true }, { key: "status", label: "STATUS", status: true }],
  },
  payments: {
    title: "Rent payments", singular: "payment", description: "Start a rent payment and track its confirmation.", icon: "receipt",
    roles: ["landlord", "agency", "tenant"], createRoles: ["agency", "tenant"],
    fields: [
      { name: "lease_id", label: "Active lease", type: "select", resource: "leases", required: true },
      { name: "amount", label: "Amount (KES)", type: "number", min: 0.01, step: "0.01", required: true },
      { name: "paid_at", label: "Date and time received", type: "datetime-local", required: true },
      { name: "method", label: "Payment method", type: "select", options: [{ label: "M-Pesa", value: "mpesa" }, { label: "Bank transfer", value: "bank_transfer" }, { label: "Cash", value: "cash" }, { label: "Other", value: "other" }], required: true },
      { name: "payer_phone", label: "M-Pesa phone number", type: "tel" },
      { name: "reference", label: "Transaction reference" },
    ],
    columns: [{ key: "tenant_name", label: "TENANT" }, { key: "property_name", label: "PROPERTY" }, { key: "unit_number", label: "UNIT" }, { key: "agency_name", label: "AGENCY" }, { key: "amount", label: "AMOUNT", money: true }, { key: "method", label: "METHOD" }, { key: "reference", label: "REFERENCE" }, { key: "commission_amount", label: "COMMISSION", money: true }, { key: "landlord_amount", label: "LANDLORD NET", money: true }, { key: "paid_at", label: "DATE", date: true }, { key: "status", label: "STATUS", status: true }],
  },
  "tenant-requests": {
    title: "Requests & issues", singular: "request", description: "Report maintenance issues or lease requests, and follow manager updates and repair approvals.", icon: "tool",
    roles: ["tenant", "agency", "landlord"], createRoles: ["tenant"],
    fields: [
      { name: "lease_id", label: "Current lease", type: "select", resource: "leases", required: true },
      { name: "request_type", label: "Request type", type: "select", options: [{ label: "Report a maintenance issue", value: "maintenance" }, { label: "Request lease renewal", value: "renewal" }, { label: "Give move-out notice", value: "move_out" }], required: true },
      { name: "subject", label: "Subject", required: true },
      { name: "description", label: "Describe the issue or request", type: "textarea", required: true },
    ],
    columns: [{ key: "request_type", label: "TYPE" }, { key: "subject", label: "SUBJECT" }, { key: "description", label: "DETAILS" }, { key: "property_name", label: "PROPERTY" }, { key: "unit_number", label: "UNIT" }, { key: "maintenance_responsibility", label: "RESPONSIBILITY" }, { key: "estimated_cost", label: "ESTIMATED COST", money: true }, { key: "actual_cost", label: "FINAL COST", money: true }, { key: "contractor_name", label: "CONTRACTOR" }, { key: "scheduled_at", label: "SCHEDULED", dateTime: true }, { key: "owner_approval_status", label: "OWNER APPROVAL", status: true }, { key: "status", label: "STATUS", status: true }, { key: "response", label: "MANAGER RESPONSE" }, { key: "created_at", label: "SUBMITTED", date: true }],
  },
  "tenant-notices": {
    title: "Notices", singular: "notice", description: "Read updates shared by your property manager.", icon: "bell",
    roles: ["tenant", "agency", "landlord"], createRoles: ["agency", "landlord"],
    fields: [
      { name: "lease_id", label: "Tenant lease", type: "select", resource: "leases", required: true },
      { name: "title", label: "Notice title", required: true },
      { name: "body", label: "Notice", type: "textarea", required: true },
    ],
    columns: [{ key: "title", label: "TITLE" }, { key: "body", label: "NOTICE" }, { key: "property_name", label: "PROPERTY" }, { key: "unit_number", label: "UNIT" }, { key: "created_at", label: "POSTED", date: true }],
  },
  inspections: {
    title: "Property inspections", singular: "inspection", description: "Record move-in, routine and move-out condition checks.", icon: "file",
    roles: ["admin", "landlord", "agency", "tenant"], createRoles: ["admin", "landlord", "agency"],
    fields: [
      { name: "lease_id", label: "Lease", type: "select", resource: "leases", required: true },
      { name: "inspection_type", label: "Inspection type", type: "select", options: [{ label: "Move-in", value: "move_in" }, { label: "Routine", value: "routine" }, { label: "Move-out", value: "move_out" }], required: true },
      { name: "inspection_date", label: "Inspection date", type: "date", required: true },
      ...["kitchen", "bathroom", "living_area", "bedroom", "plumbing", "electrical", "doors_windows", "common_areas"].map((area) => ({
        name: `${area}_condition`,
        label: `${area.replace(/_/g, " ")} condition`,
        type: "select" as const,
        options: [{ label: "Not inspected", value: "not_inspected" }, { label: "Good", value: "good" }, { label: "Needs repair", value: "needs_repair" }, { label: "Damaged", value: "damaged" }],
        defaultValue: "not_inspected",
      })),
      { name: "notes", label: "Inspection notes", type: "textarea" },
    ],
    columns: [{ key: "inspection_type", label: "TYPE" }, { key: "inspection_date", label: "DATE", date: true }, { key: "tenant_name", label: "TENANT" }, { key: "property_name", label: "PROPERTY" }, { key: "unit_number", label: "UNIT" }, { key: "kitchen_condition", label: "KITCHEN" }, { key: "bathroom_condition", label: "BATHROOM" }, { key: "plumbing_condition", label: "PLUMBING" }, { key: "electrical_condition", label: "ELECTRICAL" }, { key: "notes", label: "NOTES" }, { key: "created_by", label: "RECORDED BY" }],
  },
  "activity-logs": {
    title: "Admin activity log", singular: "activity", description: "Review recent administrative and rental workflow changes.", icon: "shield",
    roles: ["admin"], createRoles: [],
    fields: [],
    columns: [{ key: "created_at", label: "WHEN", date: true }, { key: "actor_email", label: "ACTOR" }, { key: "actor_role", label: "ROLE" }, { key: "action", label: "ACTION" }, { key: "resource_type", label: "RECORD TYPE" }, { key: "summary", label: "SUMMARY" }, { key: "resource_id", label: "RECORD ID" }],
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
  { key: "landlord-statements", label: "Monthly statements", icon: "receipt", roles: ["landlord"] },
  { key: "account", label: "Account security", icon: "shield", roles: ["admin", "landlord", "agency", "tenant"] },
];
