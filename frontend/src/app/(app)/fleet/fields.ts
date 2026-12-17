import type { FieldDef } from "@/components/form-modal";
export const VEHICLE_FIELDS: FieldDef[] = [
  { key: "registration_no", label: "Registration no.", required: true, hint: "e.g. MH12AB1234" },
  { key: "category", label: "Category", type: "select", required: true, options: [["LCV", "LCV"], ["MCV", "MCV"], ["HCV", "HCV"], ["Trailer", "Trailer"]] },
  { key: "vehicle_type", label: "Body type", required: true }, { key: "make_model", label: "Make / model" },
  { key: "capacity_tonnes", label: "Capacity (tonnes)", type: "number" },
  { key: "ownership", label: "Ownership", type: "select", required: true, options: [["OWNED", "Owned"], ["ATTACHED", "Attached"], ["HIRED", "Hired"]] },
  { key: "owner_name", label: "Owner name" }, { key: "owner_phone", label: "Owner phone" }, { key: "rc_number", label: "RC number" },
  { key: "chassis_no", label: "Chassis no." }, { key: "registration_date", label: "Registration date", type: "date" },
  { key: "insurance_expiry", label: "Insurance expiry", type: "date" }, { key: "fitness_expiry", label: "Fitness expiry", type: "date" },
  { key: "permit_expiry", label: "Permit expiry", type: "date" }, { key: "puc_expiry", label: "PUC expiry", type: "date" },
  { key: "expected_kmpl", label: "Expected km/L", type: "number", hint: "Used for fuel anomaly detection" },
  { key: "odometer_km", label: "Odometer (km)", type: "number" },
];
