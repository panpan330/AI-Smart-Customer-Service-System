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
