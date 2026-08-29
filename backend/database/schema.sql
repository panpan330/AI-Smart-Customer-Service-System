-- v0.3.0 conversation schema
-- Must stay in sync with alembic migrations (0001 users, 0002 chat_sessions/messages/message_feedback).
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
