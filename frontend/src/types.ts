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
