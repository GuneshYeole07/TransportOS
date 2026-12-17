import type { FieldDef } from "@/components/form-modal";
export const CUSTOMER_FIELDS: FieldDef[] = [
  { key: "code", label: "Code", required: true }, { key: "name", label: "Legal name", required: true },
  { key: "gstin", label: "GSTIN", hint: "15 characters" }, { key: "state_code", label: "GST state code", required: true, hint: "27 = Maharashtra, 24 = Gujarat" },
  { key: "billing_address", label: "Billing address", full: true }, { key: "contact_name", label: "Contact person" },
  { key: "contact_phone", label: "Contact phone" }, { key: "contact_email", label: "Contact email" }, { key: "accounts_email", label: "Accounts / AP email" },
  { key: "whatsapp_number", label: "WhatsApp (with 91)" }, { key: "payment_terms_days", label: "Payment terms (days)", type: "number", required: true },
  { key: "gst_rate", label: "GST rate", type: "select", required: true, options: [["12", "12% (forward charge)"], ["5", "5%"], ["18", "18%"], ["0", "Exempt"]] },
  { key: "reverse_charge", label: "Reverse charge (RCM)", type: "checkbox" }, { key: "reminders_enabled", label: "Automatic reminders", type: "checkbox" },
  { key: "credit_limit", label: "Credit limit (₹)" },
];
