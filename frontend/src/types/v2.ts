// Strict TypeScript interfaces mirroring FastAPI v2 Phases 8–13 schemas.

export interface V2UserPublic {
  id: number
  username: string
  email: string
  is_admin: boolean
  profile_complete: boolean
}

export interface V2LoginResponse {
  access_token: string
  token_type: string
  expires_in: number
  user: V2UserPublic
}

export interface MlStatusResponse {
  model_loaded: boolean
  model_version: string
  mode: string
  artifact_path: string
  feature_names: string[]
  is_calibrated: boolean
  trained_at?: string | null
  evaluation_metrics: Record<string, number | string>
}

export interface SharedDonorCampaignSummary {
  campaign_id: number
  shared_donors: number
}

export interface StoredAssessmentSummary {
  id: number
  entity_type: string
  entity_id: number
  model_version: string
  raw_anomaly_score?: number | null
  risk_band: string
  is_calibrated: boolean
  reason_codes: string[]
  assessed_at?: string | null
}

export interface CampaignGraphRiskResponse {
  campaign_id: number
  campaign_title: string
  unique_donors: number
  donation_count: number
  total_inr: number
  connected_component_nodes: number
  donor_concentration_ratio: number
  self_donation_count: number
  self_donation_inr: number
  shared_donor_campaigns: SharedDonorCampaignSummary[]
  graph_signals: string[]
  recent_assessments: StoredAssessmentSummary[]
  disclaimer: string
}

export interface DocumentFindingRead {
  id: number
  document_id: number
  campaign_id: number
  extracted_text?: string | null
  extracted_amount?: number | null
  extracted_currency?: string | null
  extracted_date?: string | null
  issuer_name?: string | null
  confidence_score?: number | null
  mismatch_flagged: boolean
  mismatch_notes?: string | null
  review_status: 'pending_review' | 'confirmed_match' | 'confirmed_mismatch' | 'uncertain' | string
  reviewed_by?: number | null
  reviewed_at?: string | null
  created_at?: string | null
}

export interface DocumentSummary {
  id: number
  campaign_id: number
  uploaded_by: number
  original_filename: string
  mime_type: string
  file_size_bytes: number
  sha256_hash: string
  ocr_status: 'pending' | 'processing' | 'completed' | 'failed' | string
  created_at?: string | null
  latest_finding?: DocumentFindingRead | null
}

export interface DocumentListResponse {
  campaign_id: number
  count: number
  items: DocumentSummary[]
}

export interface RagFailedDocumentDetail {
  document_id: number
  filename: string
  ocr_status: string
  reason: string
}

export interface RagIndexResponse {
  campaign_id: number
  documents_indexed: number
  documents_processed?: number
  chunks_created: number
  embeddings_generated?: number
  chunks_stored?: number
  failed_documents?: number
  failed_document_details?: RagFailedDocumentDetail[]
  embedding_backend: string
  skipped_unready_documents: number
  untrusted_directive_chunks: number
}

export interface RetrievedChunkCitation {
  chunk_id: number
  document_id: number
  campaign_id: number
  original_filename: string
  chunk_index: number
  chunk_text: string
  similarity: number
  finding_review_status: string
  contains_untrusted_directive: boolean
}

export interface RagSearchResponse {
  campaign_id: number
  query: string
  embedding_backend: string
  total_chunks_searched: number
  has_sufficient_evidence: boolean
  indexed_documents_count?: number
  unindexed_completed_documents?: number
  status_note?: string | null
  citations: RetrievedChunkCitation[]
}

export interface RagQueryLLMOutput {
  answer: string
  cited_chunk_ids: number[]
  conflicting_claims: string[]
  missing_evidence_gaps: string[]
  contains_untrusted_directives: boolean
  grounded: boolean
  human_review_required: true
}

export interface RagQueryResponse {
  campaign_id: number
  question: string
  embedding_backend: string
  llm_provider?: string | null
  llm_model?: string | null
  has_sufficient_evidence: boolean
  citation_mismatch_detected: boolean
  untrusted_directive_detected: boolean
  answer: RagQueryLLMOutput
  citations: RetrievedChunkCitation[]
  disclaimer: string
}

export interface EvidenceItem {
  source_type: string
  source_ref: string
  title: string
  finding: string
  confidence_or_calibration_note: string
  flagged: boolean
}

export interface InvestigationRead {
  id: number
  campaign_id: number
  requested_by?: number | null
  status: string
  summary?: string | null
  evidence_items: EvidenceItem[]
  open_questions: string[]
  uncertainty_notes?: string | null
  human_decision: 'pending' | 'approved' | 'rejected' | 'needs_info' | string
  decision_notes?: string | null
  decided_by?: number | null
  created_at?: string | null
  decided_at?: string | null
  step_trace: string[]
  route_branch?: string | null
  untrusted_directive_detected: boolean
  used_llm_synthesis: boolean
  human_review_required: true
  disclaimer: string
}

export interface InvestigationListResponse {
  count: number
  items: InvestigationRead[]
}

export interface InvestigationClearResponse {
  message: string
  investigation_id: number
  campaign_id: number
}

export interface BlockchainStatusResponse {
  enabled: boolean
  rpc_configured: boolean
  contract_configured: boolean
  web3_available: boolean
  chain_id: number
  network: string
  contract_address?: string | null
  etherscan_tx_base: string
  abi_functions: string[]
  abi_events: string[]
  disclaimer: string
}

export interface BlockchainRecordRead {
  id: number
  donation_id?: number | null
  campaign_id: number
  chain_id: number
  contract_address: string
  tx_hash: string
  block_number?: number | null
  event_name: string
  verification_status: 'pending' | 'verified' | 'mismatch' | 'failed' | string
  verified_at?: string | null
  created_at?: string | null
  etherscan_url: string
}

export interface BlockchainRecordListResponse {
  campaign_id?: number | null
  count: number
  items: BlockchainRecordRead[]
  stored_donation_hashes?: StoredDonationTxRead[]
  disclaimer: string
}

export interface StoredDonationTxRead {
  donation_id: number
  campaign_id: number
  amount: number
  currency: string
  tx_hash: string
  valid_tx_hash: boolean
  etherscan_url?: string | null
}

export interface BlockchainHealthResponse {
  enabled: boolean
  rpc_configured: boolean
  reachable: boolean
  expected_chain_id: number
  chain_id_observed?: number | null
  network_match?: boolean | null
  network: string
  block_number?: number | null
  latency_ms?: number | null
  contract_configured: boolean
  status: 'healthy' | 'not_configured' | 'unreachable' | 'network_mismatch' | string
  message: string
}

export interface DecodedDonationEvent {
  transaction_id: number
  donor_address: string
  campaign_title: string
  amount_subunits: number
  amount_major_units: number
  is_suspicious: boolean
  block_timestamp?: number | null
}

export interface BlockchainVerifyResponse {
  record?: BlockchainRecordRead | null
  tx_hash?: string | null
  block_number?: number | null
  rpc_checked: boolean
  receipt_status?: number | null
  chain_id_observed?: number | null
  contract_matched?: boolean | null
  decoded_event?: DecodedDonationEvent | null
  mismatch_reasons: string[]
  verification_status: 'pending' | 'verified' | 'mismatch' | 'failed' | string
  message: string
  disclaimer: string
}

export interface DocumentUploadResponse {
  document_id: number
  campaign_id: number
  original_filename: string
  mime_type: string
  file_size_bytes: number
  sha256_hash: string
  ocr_status: string
  queue_status: string
}

export interface LLMStatusResponse {
  provider: string
  model: string
  embedding_model: string
  configured: boolean
  temperature: number
  max_input_tokens: number
  max_output_tokens: number
  timeout_seconds: number
  configuration_message?: string | null
  tool_schemas_defined: number
}

export interface CampaignBriefingOutput {
  evidence_summary: string
  cited_facts: string[]
  missing_evidence_gaps: string[]
  uncertainties: string[]
  recommended_admin_checks: string[]
  contains_untrusted_directives: boolean
  grounded: boolean
  human_review_required: true
}

export interface CampaignBriefingResponse {
  campaign_id: number
  provider: string
  model: string
  temperature: number
  prompt_tokens_estimated: number
  was_truncated: boolean
  untrusted_directive_detected: boolean
  briefing: CampaignBriefingOutput
  disclaimer: string
}
