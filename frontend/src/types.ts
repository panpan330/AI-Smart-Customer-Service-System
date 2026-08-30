export interface LiveHealth {
  status: string
  service: string
  version: string
}

export interface DependencyStates {
  mysql: string
  qdrant: string
  llm_config: string
  embedding_config: string
}

export interface ReadyHealth {
  status: string
  dependencies: DependencyStates
}

export interface AuthUser {
  id: string
  email: string | null
  phone: string | null
  role: string
  status: string
  created_at: string
}

export interface TokenResponse {
  access_token: string
  token_type: string
  expires_in: number
  user: AuthUser
}

export interface ErrorDetail {
  code: string
  message: string
  details: Record<string, unknown>
  retryable: boolean
}

export interface ErrorEnvelope {
  error: ErrorDetail
  request_id: string
}

export interface SuccessEnvelope<T> {
  data: T
  request_id: string
}

// ---- v0.3 conversation types ----

export interface SessionSummary {
  id: string
  title: string
  status: string
  message_count: number
  last_message_preview: string | null
  last_message_at: string | null
  created_at: string
}

export interface SessionDetail {
  id: string
  title: string
  status: string
  message_count: number
  last_message_at: string | null
  created_at: string
  updated_at: string
}

export interface PaginationMeta {
  page: number
  page_size: number
  total: number
  total_pages: number
}

export interface SessionListData {
  items: SessionSummary[]
}

export interface SessionListEnvelope {
  data: SessionListData
  meta: PaginationMeta
  request_id: string
}

export type FeedbackRating = 'like' | 'dislike'

export interface Feedback {
  id: string
  message_id: string
  rating: FeedbackRating
  comment: string | null
  created_at: string
  updated_at: string
}

export interface Citation {
  source_no: number
  citation_key: string
  document_id: string | null
  document_name: string
  snippet: string
  heading: string | null
  page_start: number | null
  page_end: number | null
}

export interface ChatMessage {
  id: string
  sequence_no: number
  role: 'user' | 'assistant'
  content: string
  status: string
  intent: string | null
  finish_reason: string | null
  citations: Citation[]
  suggestions: string[]
  feedback: Feedback | null
  created_at: string
}

export interface MessagePage {
  items: ChatMessage[]
  has_more: boolean
  next_after_sequence_no: number
}

export interface FeedbackPayload {
  rating: FeedbackRating
  comment: string | null
}

// ---- v0.4 admin / knowledge base types ----

export interface ErrorSummary {
  code: string
  message: string
}

export interface KnowledgeBase {
  id: string
  name: string
  description: string
  routing_keywords: string[]
  status: 'active' | 'archived'
  document_count: number
  ready_document_count: number
  created_at: string
  updated_at: string
}

export interface KnowledgeBasePayload {
  name?: string
  description?: string
  routing_keywords?: string[]
  status?: 'active' | 'archived'
}

export interface KnowledgeBasePage {
  items: KnowledgeBase[]
}

export interface KnowledgeBaseListEnvelope {
  data: KnowledgeBasePage
  meta: PaginationMeta
  request_id: string
}

export interface UploadDocument {
  id: string
  knowledge_base_id: string
  name: string
  file_type: string
  file_size: number
  status: string
  failure_stage: string | null
  error: ErrorSummary | null
  created_at: string
}

export interface UploadJob {
  id: string
  operation: string
  status: string
}

export interface UploadResponse {
  document: UploadDocument
  job: UploadJob
}

export interface DocumentListItem {
  id: string
  name: string
  file_type: string
  file_size: number
  status: string
  chunk_count: number
  uploaded_at: string
  indexed_at: string | null
  failure_stage?: string | null
  error?: ErrorSummary | null
}

export interface DocumentPage {
  items: DocumentListItem[]
}

export interface DocumentListEnvelope {
  data: DocumentPage
  meta: PaginationMeta
  request_id: string
}

export interface DocumentJobSummary {
  id: string
  operation: string
  status: string
  attempt_count: number
  max_attempts: number
  available_at: string
  started_at: string | null
  finished_at: string | null
  last_error: ErrorSummary | null
}

export interface DocumentDetail {
  id: string
  knowledge_base_id: string
  name: string
  file_type: string
  mime_type: string
  file_size: number
  content_hash: string
  status: string
  active_index_version: string | null
  parser_version: string | null
  chunk_count: number
  failure_stage: string | null
  error: ErrorSummary | null
  indexed_at: string | null
  deleted_at: string | null
  created_at: string
  updated_at: string
  recent_job: DocumentJobSummary | null
}

export interface DeleteDocumentResponse {
  document_id: string
  status: string
  job_id: string
}

export interface RetryDocumentResponse {
  document: UploadDocument
  job: UploadJob
}

// ---- v1.3 admin console types ----

export interface MaskedUser {
  user_id: string
  account: string | null
}

export interface AdminSessionItem {
  id: string
  title: string
  status: string
  user: MaskedUser
  message_count: number
  intent: string | null
  has_dislike: boolean
  last_message_at: string | null
  created_at: string
}

export interface AdminSessionListEnvelope {
  data: { items: AdminSessionItem[] }
  meta: PaginationMeta
  request_id: string
}

export interface AdminFeedbackItem {
  id: string
  user: MaskedUser
  session_id: string
  rating: 'like' | 'dislike'
  comment: string | null
  question_summary: string | null
  answer_summary: string | null
  citation_count: number
  created_at: string
}

export interface AdminFeedbackListEnvelope {
  data: { items: AdminFeedbackItem[] }
  meta: PaginationMeta
  request_id: string
}

export interface AdminMetricsOverview {
  accepted_questions: number
  completed_answers: number
  fallback_answers: number
  failed_answers: number
  fallback_rate: number
  positive_feedback: number
  negative_feedback: number
  average_first_token_latency_ms: number
}

export interface AdminMetricsOverviewEnvelope {
  data: AdminMetricsOverview
  request_id: string
}

export interface AdminDailyItem {
  date: string
  accepted_questions: number
  completed_answers: number
  fallback_answers: number
  failed_answers: number
}

export interface AdminMetricsDailyEnvelope {
  data: { timezone: string; items: AdminDailyItem[] }
  request_id: string
}

export interface AdminSessionDetail extends SessionDetail {
  user: MaskedUser
}
