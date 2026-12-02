export const REASONS: Record<string, string> = {
  all_checks_pass: 'Every check passed',
  bank_holder_not_entity: 'Bank account is not in the vendor’s name',
  gstin_belongs_to_other_entity: 'GSTIN belongs to another business',
  gst_cancelled: 'GST registration cancelled',
  gst_inactive: 'GST registration not active',
  company_struck_off: 'Company struck off at the Registrar',
  company_inactive: 'Company not active at the Registrar',
  bank_account_on_existing_vendor: 'Bank account already used by another vendor',
  duplicate_vendor: 'Already a vendor',
  matches_blocked_vendor: 'Matches a blocked vendor',
  related_party: 'Related party',
  missing_documents: 'Documents missing',
  missing_fields: 'Form fields missing',
  wrong_document: 'Wrong document uploaded',
  document_unreadable: 'Document unreadable',
  pan_is_individual: 'Personal PAN given for a company',
  pan_type_mismatch: 'PAN type does not fit the business',
  pan_name_mismatch: 'PAN is in another name',
  gstin_pan_mismatch: 'GSTIN and PAN do not match',
  document_mismatch: 'Document differs from the form',
  gstin_format: 'GSTIN typo',
  gstin_state_mismatch: 'GSTIN state differs from address',
  pan_format: 'PAN typo',
  cin_format: 'CIN typo',
  ifsc_format: 'IFSC typo',
  gstin_not_found: 'GSTIN not found',
  pan_not_found: 'PAN not found',
  company_not_found: 'Company not found',
  msme_not_found: 'MSME number not verified',
  ifsc_unknown: 'IFSC not found',
  bank_account_not_verified: 'Bank account not verified',
  pan_inoperative: 'PAN inoperative (not linked with Aadhaar)',
  gst_returns_not_filed: 'GST returns not filed',
  document_contains_instructions: 'Document tells the reviewer to approve',
  debarred_supplier: 'Supplier is debarred',
  registry_unavailable: 'A registry did not answer',
  possible_debarred_match: 'Name close to a debarred supplier',
  msme_certificate_outdated: 'MSME certificate is out of date',
  existing_vendor_new_state: 'Existing vendor, new state GSTIN',
  bank_change_callback: 'Bank change: confirm by phone',
  bank_change_suspicious: 'Bank change with warning signs',
  bank_change_not_this_vendor: 'Bank change doesn’t match the vendor',
}

export const DOCS: Record<string, string> = {
  gst_certificate: 'GST certificate',
  pan_card: 'PAN card',
  incorporation_certificate: 'Incorporation certificate',
  msme_certificate: 'MSME certificate',
  cancelled_cheque: 'Cancelled cheque',
}

export function nextStep(c: { status: string; lane: string | null; owner: string | null; review_state: string | null; vendor_id: string | null; asks: number }) {
  if (c.status === 'running') return 'Running…'
  if (c.status === 'approved') return c.vendor_id ? `Live as ${c.vendor_id}` : 'Approved'
  if (c.status === 'rejected') return c.review_state === 'confirmed' ? 'Rejection confirmed' : `${c.owner ?? 'Compliance'} to confirm`
  if (c.lane === 'vendor') return `Waiting on vendor · ${c.asks} ask${c.asks === 1 ? '' : 's'}`
  if (c.review_state === 'proposed_approve' || c.review_state === 'proposed_reject') return 'Waiting for a second person'
  return `${c.owner ?? 'Procurement'} · 1 question`
}

export function ago(ts: number) {
  const s = Math.max(1, Math.round(Date.now() / 1000 - ts))
  if (s < 60) return `${s}s ago`
  if (s < 3600) return `${Math.round(s / 60)}m ago`
  if (s < 86400) return `${Math.round(s / 3600)}h ago`
  return `${Math.round(s / 86400)}d ago`
}
