-- v0.4.0 knowledge base schema
-- Must stay in sync with alembic migrations (0001-0003).
-- No account, password, test message or test user data is included.

CREATE TABLE IF NOT EXISTS `users` (
  `id` CHAR(36) NOT NULL,
  `email` VARCHAR(255) NULL,
  `phone` VARCHAR(32) NULL,
  `password_hash` VARCHAR(255) NOT NULL,
  `role` VARCHAR(20) COLLATE utf8mb4_bin NOT NULL,
  `status` VARCHAR(20) COLLATE utf8mb4_bin NOT NULL,
  `last_login_at` DATETIME(6) NULL,
  `created_at` DATETIME(6) NOT NULL,
  `updated_at` DATETIME(6) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_users_email` (`email`),
  UNIQUE KEY `uk_users_phone` (`phone`),
  CONSTRAINT `ck_users_identity_present` CHECK (`email` IS NOT NULL OR `phone` IS NOT NULL),
  CONSTRAINT `ck_users_role_valid` CHECK (`role` IN ('USER', 'ADMIN')),
  CONSTRAINT `ck_users_status_valid` CHECK (`status` IN ('ACTIVE', 'DISABLED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `chat_sessions` (
  `id` CHAR(36) NOT NULL,
  `user_id` CHAR(36) NOT NULL,
  `title` VARCHAR(200) NOT NULL,
  `status` VARCHAR(20) COLLATE utf8mb4_bin NOT NULL,
  `last_message_at` DATETIME(6) NULL,
  `created_at` DATETIME(6) NOT NULL,
  `updated_at` DATETIME(6) NOT NULL,
  PRIMARY KEY (`id`),
  KEY `ix_chat_sessions_user_last_message` (`user_id`, `last_message_at` DESC),
  KEY `ix_chat_sessions_user_status_updated` (`user_id`, `status`, `updated_at` DESC),
  CONSTRAINT `fk_chat_sessions_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE RESTRICT,
  CONSTRAINT `ck_chat_sessions_status_valid` CHECK (`status` IN ('ACTIVE', 'ARCHIVED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `messages` (
  `id` CHAR(36) NOT NULL,
  `session_id` CHAR(36) NOT NULL,
  `sequence_no` INT UNSIGNED NOT NULL,
  `role` VARCHAR(20) COLLATE utf8mb4_bin NOT NULL,
  `content` MEDIUMTEXT NOT NULL,
  `status` VARCHAR(20) COLLATE utf8mb4_bin NOT NULL,
  `intent_code` VARCHAR(40) NULL,
  `finish_reason` VARCHAR(40) NULL,
  `created_at` DATETIME(6) NOT NULL,
  `updated_at` DATETIME(6) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_messages_session_sequence` (`session_id`, `sequence_no`),
  CONSTRAINT `fk_messages_session` FOREIGN KEY (`session_id`) REFERENCES `chat_sessions` (`id`) ON DELETE RESTRICT,
  CONSTRAINT `ck_messages_sequence_positive` CHECK (`sequence_no` > 0),
  CONSTRAINT `ck_messages_role_valid` CHECK (`role` IN ('USER', 'ASSISTANT')),
  CONSTRAINT `ck_messages_status_valid` CHECK (`status` IN ('PENDING', 'STREAMING', 'COMPLETED', 'FAILED', 'CANCELLED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `message_feedback` (
  `id` CHAR(36) NOT NULL,
  `user_id` CHAR(36) NOT NULL,
  `assistant_message_id` CHAR(36) NOT NULL,
  `rating` TINYINT NOT NULL,
  `comment` VARCHAR(1000) NULL,
  `created_at` DATETIME(6) NOT NULL,
  `updated_at` DATETIME(6) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_message_feedback_user_message` (`user_id`, `assistant_message_id`),
  KEY `ix_message_feedback_assistant_message` (`assistant_message_id`),
  CONSTRAINT `fk_message_feedback_user` FOREIGN KEY (`user_id`) REFERENCES `users` (`id`) ON DELETE RESTRICT,
  CONSTRAINT `fk_message_feedback_message` FOREIGN KEY (`assistant_message_id`) REFERENCES `messages` (`id`) ON DELETE CASCADE,
  CONSTRAINT `ck_message_feedback_rating_valid` CHECK (`rating` IN (1, -1))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `knowledge_bases` (
  `id` CHAR(36) NOT NULL,
  `name` VARCHAR(150) NOT NULL,
  `description` TEXT NOT NULL,
  `routing_keywords` JSON NOT NULL,
  `status` VARCHAR(20) COLLATE utf8mb4_bin NOT NULL,
  `created_by` CHAR(36) NOT NULL,
  `created_at` DATETIME(6) NOT NULL,
  `updated_at` DATETIME(6) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_knowledge_bases_name` (`name`),
  KEY `ix_knowledge_bases_status_created` (`status`, `created_at` DESC),
  CONSTRAINT `fk_knowledge_bases_created_by` FOREIGN KEY (`created_by`) REFERENCES `users` (`id`) ON DELETE RESTRICT,
  CONSTRAINT `ck_knowledge_bases_status_valid` CHECK (`status` IN ('ACTIVE', 'ARCHIVED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `index_versions` (
  `id` CHAR(36) NOT NULL,
  `version_name` VARCHAR(150) NOT NULL,
  `qdrant_collection` VARCHAR(255) NOT NULL,
  `status` VARCHAR(20) COLLATE utf8mb4_bin NOT NULL,
  `embedding_provider` VARCHAR(40) NOT NULL,
  `embedding_model` VARCHAR(100) NOT NULL,
  `embedding_dimensions` INT UNSIGNED NOT NULL,
  `chunk_strategy` VARCHAR(40) NOT NULL,
  `chunk_strategy_version` VARCHAR(40) NOT NULL,
  `chunk_size` INT UNSIGNED NOT NULL,
  `chunk_overlap` INT UNSIGNED NOT NULL,
  `sparse_algorithm` VARCHAR(40) NOT NULL,
  `sparse_tokenizer` VARCHAR(40) NOT NULL,
  `config_json` JSON NOT NULL,
  `config_hash` CHAR(64) NOT NULL,
  `activated_at` DATETIME(6) NULL,
  `created_at` DATETIME(6) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_index_versions_version_name` (`version_name`),
  UNIQUE KEY `uk_index_versions_qdrant_collection` (`qdrant_collection`),
  UNIQUE KEY `uk_index_versions_config_hash` (`config_hash`),
  CONSTRAINT `ck_index_versions_status_valid` CHECK (`status` IN ('BUILDING', 'ACTIVE', 'RETIRED', 'FAILED')),
  CONSTRAINT `ck_index_versions_dimensions_positive` CHECK (`embedding_dimensions` > 0),
  CONSTRAINT `ck_index_versions_chunk_size_positive` CHECK (`chunk_size` > 0),
  CONSTRAINT `ck_index_versions_overlap_range` CHECK (`chunk_overlap` >= 0 AND `chunk_overlap` < `chunk_size`)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `documents` (
  `id` CHAR(36) NOT NULL,
  `knowledge_base_id` CHAR(36) NOT NULL,
  `uploaded_by` CHAR(36) NOT NULL,
  `original_name` VARCHAR(255) NOT NULL,
  `file_extension` VARCHAR(10) NOT NULL,
  `mime_type` VARCHAR(100) NOT NULL,
  `file_size` BIGINT UNSIGNED NOT NULL,
  `storage_key` VARCHAR(512) NOT NULL,
  `content_hash` CHAR(64) NOT NULL,
  `active_content_hash` CHAR(64) GENERATED ALWAYS AS (CASE WHEN `status` <> 'DELETED' THEN `content_hash` ELSE NULL END) STORED,
  `active_index_version_id` CHAR(36) NULL,
  `status` VARCHAR(20) COLLATE utf8mb4_bin NOT NULL,
  `parser_version` VARCHAR(40) NULL,
  `chunk_count` INT UNSIGNED NOT NULL DEFAULT 0,
  `failure_stage` VARCHAR(40) NULL,
  `error_code` VARCHAR(40) NULL,
  `error_message` VARCHAR(500) NULL,
  `indexed_at` DATETIME(6) NULL,
  `deleted_at` DATETIME(6) NULL,
  `created_at` DATETIME(6) NOT NULL,
  `updated_at` DATETIME(6) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_documents_kb_active_hash` (`knowledge_base_id`, `active_content_hash`),
  KEY `ix_documents_kb_status_created` (`knowledge_base_id`, `status`, `created_at` DESC),
  KEY `ix_documents_active_index_version` (`active_index_version_id`),
  CONSTRAINT `fk_documents_knowledge_base` FOREIGN KEY (`knowledge_base_id`) REFERENCES `knowledge_bases` (`id`) ON DELETE RESTRICT,
  CONSTRAINT `fk_documents_uploaded_by` FOREIGN KEY (`uploaded_by`) REFERENCES `users` (`id`) ON DELETE RESTRICT,
  CONSTRAINT `fk_documents_active_index_version` FOREIGN KEY (`active_index_version_id`) REFERENCES `index_versions` (`id`) ON DELETE RESTRICT,
  CONSTRAINT `ck_documents_status_valid` CHECK (`status` IN ('PROCESSING', 'READY', 'FAILED', 'DELETING', 'DELETE_FAILED', 'DELETED'))
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS `document_jobs` (
  `id` CHAR(36) NOT NULL,
  `document_id` CHAR(36) NOT NULL,
  `target_index_version_id` CHAR(36) NULL,
  `operation` VARCHAR(20) COLLATE utf8mb4_bin NOT NULL,
  `status` VARCHAR(20) COLLATE utf8mb4_bin NOT NULL,
  `idempotency_key` VARCHAR(200) NOT NULL,
  `attempt_count` INT UNSIGNED NOT NULL DEFAULT 0,
  `max_attempts` INT UNSIGNED NOT NULL,
  `available_at` DATETIME(6) NOT NULL,
  `lease_owner` VARCHAR(100) NULL,
  `lease_expires_at` DATETIME(6) NULL,
  `last_error_code` VARCHAR(40) NULL,
  `last_error_message` VARCHAR(500) NULL,
  `started_at` DATETIME(6) NULL,
  `finished_at` DATETIME(6) NULL,
  `created_at` DATETIME(6) NOT NULL,
  `updated_at` DATETIME(6) NOT NULL,
  PRIMARY KEY (`id`),
  UNIQUE KEY `uk_document_jobs_idempotency_key` (`idempotency_key`),
  KEY `ix_document_jobs_claim` (`status`, `available_at`, `lease_expires_at`),
  KEY `ix_document_jobs_document` (`document_id`),
  CONSTRAINT `fk_document_jobs_document` FOREIGN KEY (`document_id`) REFERENCES `documents` (`id`) ON DELETE CASCADE,
  CONSTRAINT `fk_document_jobs_target_index_version` FOREIGN KEY (`target_index_version_id`) REFERENCES `index_versions` (`id`) ON DELETE RESTRICT,
  CONSTRAINT `ck_document_jobs_operation_valid` CHECK (`operation` IN ('INDEX', 'DELETE', 'OCR')),
  CONSTRAINT `ck_document_jobs_status_valid` CHECK (`status` IN ('PENDING', 'RUNNING', 'RETRY_WAIT', 'SUCCEEDED', 'FAILED', 'CANCELLED')),
  CONSTRAINT `ck_document_jobs_attempt_non_negative` CHECK (`attempt_count` >= 0),
  CONSTRAINT `ck_document_jobs_max_attempts_positive` CHECK (`max_attempts` > 0)
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
