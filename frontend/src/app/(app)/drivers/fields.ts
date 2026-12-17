import type { FieldDef } from "@/components/form-modal";
export const DRIVER_FIELDS: FieldDef[] = [
  { key: "full_name", label: "Full name", required: true }, { key: "phone", label: "Mobile", required: true, hint: "10 digits" },
  { key: "alt_phone", label: "Alternate phone" }, { key: "licence_no", label: "Licence no.", required: true },
  { key: "licence_class", label: "Licence class" }, { key: "licence_expiry", label: "Licence expiry", type: "date" },
  { key: "emergency_contact_name", label: "Emergency contact" }, { key: "emergency_contact_phone", label: "Emergency phone" },
  { key: "joined_on", label: "Joined on", type: "date" }, { key: "address", label: "Address", full: true },
];