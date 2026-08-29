-- v0.2.0 users table
-- Must stay in sync with alembic/versions/0001_create_users.py.
-- No account, password or test user data is included.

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
