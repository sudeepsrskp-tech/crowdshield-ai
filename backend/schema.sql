-- schema.sql
-- Intelligent Crowdfunding System with Anomaly Detection Using Blockchain
-- Run this once against an empty database:
--   mysql -u root -p < schema.sql

CREATE DATABASE IF NOT EXISTS crowdfunding_db
  CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci;

USE crowdfunding_db;

-- ─────────────────────────────────────────────
-- USERS
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS users (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    username          VARCHAR(50)  NOT NULL UNIQUE,
    email             VARCHAR(120) NOT NULL UNIQUE,
    password_hash     VARCHAR(255) NOT NULL,
    is_admin          BOOLEAN      NOT NULL DEFAULT FALSE,
    full_name         VARCHAR(100),
    phone             VARCHAR(20),
    street_address    VARCHAR(255),
    city              VARCHAR(100),
    country           VARCHAR(100),
    bio               VARCHAR(500),
    profile_complete       BOOLEAN      NOT NULL DEFAULT FALSE,
    failed_login_attempts  INT          NOT NULL DEFAULT 0,
    created_at             TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- ─────────────────────────────────────────────
-- KEYSTROKE BIOMETRICS
-- ─────────────────────────────────────────────
-- One baseline profile per user, built from their registration typing sample
-- and refined slightly on every successful login.
CREATE TABLE IF NOT EXISTS keystroke_profiles (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    user_id           INT NOT NULL UNIQUE,
    avg_dwell_ms      FLOAT NOT NULL DEFAULT 0,
    avg_flight_ms     FLOAT NOT NULL DEFAULT 0,
    avg_total_ms      FLOAT NOT NULL DEFAULT 0,
    protected_profile TEXT  NULL,
    sample_count      INT   NOT NULL DEFAULT 1,
    updated_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Every login/register attempt's aggregate timing summary + PoW proof, for the
-- admin "Keystroke Activity (Proof of Work)" log. Never stores passwords or
-- raw keystrokes - only aggregate timing metrics, outcome status, and SHA-256 PoW hash.
CREATE TABLE IF NOT EXISTS keystroke_logs (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    user_id           INT NULL,
    email_attempt     VARCHAR(120),
    event_type        VARCHAR(20) NOT NULL,   -- 'register' | 'login'
    page              VARCHAR(50) NOT NULL,
    key_count         INT NOT NULL,
    avg_dwell_ms      FLOAT,
    avg_flight_ms     FLOAT,
    pause_count       INT NOT NULL DEFAULT 0,
    backspace_count   INT NOT NULL DEFAULT 0,
    long_press_count  INT NOT NULL DEFAULT 0,
    distance_score    FLOAT,
    match_status      VARCHAR(20) NOT NULL DEFAULT 'enrolled',
    is_suspicious     BOOLEAN NOT NULL DEFAULT FALSE,
    pow_hash          VARCHAR(64) NOT NULL,
    pow_nonce         INT NOT NULL,
    created_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- Active 6-hour blocks triggered by failed password attempts or suspicious keystroke behaviour.
CREATE TABLE IF NOT EXISTS login_blocks (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    user_id           INT NOT NULL,
    reason            VARCHAR(255),
    blocked_until     DATETIME NOT NULL,
    created_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    unblocked_early   BOOLEAN NOT NULL DEFAULT FALSE,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ─────────────────────────────────────────────
-- CAMPAIGNS
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS campaigns (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    title             VARCHAR(150) NOT NULL,
    description       TEXT NOT NULL,
    goal_amount       DECIMAL(12,2) NOT NULL,
    current_amount    DECIMAL(12,2) NOT NULL DEFAULT 0,
    currency          VARCHAR(3) NOT NULL DEFAULT 'INR',
    creator_id        INT NOT NULL,
    status                 ENUM('pending','approved','rejected') NOT NULL DEFAULT 'pending',
    is_active              BOOLEAN NOT NULL DEFAULT TRUE,
    risk_flagged           BOOLEAN NOT NULL DEFAULT FALSE,
    risk_reasons           TEXT NULL,
    transparency_plan_json LONGTEXT NULL,
    archived_at            TIMESTAMP NULL,
    anonymized_at          TIMESTAMP NULL,
    created_at             TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at             TIMESTAMP NULL ON UPDATE CURRENT_TIMESTAMP,
    reviewed_at            TIMESTAMP NULL,
    FOREIGN KEY (creator_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ─────────────────────────────────────────────
-- DONATIONS
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS donations (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    amount              DECIMAL(12,2) NOT NULL,
    currency            VARCHAR(3) NOT NULL DEFAULT 'INR',
    campaign_id         INT NOT NULL,
    donor_id            INT NOT NULL,
    payment_method      VARCHAR(30) NOT NULL DEFAULT 'upi',
    payment_status      VARCHAR(20) NOT NULL DEFAULT 'paid',
    provider_order_id   VARCHAR(100) NULL,
    provider_payment_id VARCHAR(100) NULL,
    is_suspicious       BOOLEAN NOT NULL DEFAULT FALSE,
    anomaly_score     FLOAT,
    risk_level        VARCHAR(20) NOT NULL DEFAULT 'Low',
    risk_reasons      TEXT NULL,
    review_status     VARCHAR(30) NOT NULL DEFAULT 'none',
    reviewed_at       TIMESTAMP NULL,
    reviewed_by       INT NULL,
    tx_hash           VARCHAR(100) DEFAULT '',
    donated_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE,
    FOREIGN KEY (donor_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ─────────────────────────────────────────────
-- NOTIFICATIONS
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS notifications (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    user_id           INT NOT NULL,
    title             VARCHAR(150) NOT NULL,
    message           TEXT NOT NULL,
    type              VARCHAR(30) NOT NULL DEFAULT 'info',  -- info | warning | danger | success
    is_read           BOOLEAN NOT NULL DEFAULT FALSE,
    created_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ─────────────────────────────────────────────
-- FRAUD RISK EVENTS (never stores passwords, raw payment details, or protected PII)
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS fraud_risk_events (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    entity_type       VARCHAR(30) NOT NULL,   -- 'donation' | 'campaign' | 'account' | 'payment'
    entity_id         INT NOT NULL,
    user_id           INT NULL,
    event_type        VARCHAR(40) NOT NULL,
    risk_score        FLOAT NULL,
    risk_level        VARCHAR(20) NOT NULL DEFAULT 'Low',
    reason_codes      TEXT NULL,
    review_status     VARCHAR(30) NOT NULL DEFAULT 'pending_review',
    provider_event_id VARCHAR(120) NULL UNIQUE,
    created_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at       TIMESTAMP NULL,
    reviewed_by       INT NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- ─────────────────────────────────────────────
-- PAYMENT TRANSACTIONS (Razorpay Orders / Gateway Lifecycle)
-- Never stores raw card numbers, CVVs, expiry dates, UPI PINs, or secrets.
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS payment_transactions (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    user_id             INT NOT NULL,
    campaign_id         INT NOT NULL,
    donation_id         INT NULL,
    provider            VARCHAR(30) NOT NULL DEFAULT 'razorpay',
    payment_method      VARCHAR(30) NOT NULL DEFAULT 'upi',
    amount              DECIMAL(12,2) NOT NULL,
    amount_paise        BIGINT NOT NULL,
    currency            VARCHAR(3) NOT NULL DEFAULT 'INR',
    receipt             VARCHAR(80) NOT NULL UNIQUE,
    provider_order_id   VARCHAR(100) NULL UNIQUE,
    provider_payment_id VARCHAR(100) NULL UNIQUE,
    provider_refund_id  VARCHAR(100) NULL,
    status              ENUM('pending','paid','failed','cancelled','refunded') NOT NULL DEFAULT 'pending',
    failure_reason      VARCHAR(255) NULL,
    created_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMP NULL ON UPDATE CURRENT_TIMESTAMP,
    verified_at         TIMESTAMP NULL,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE,
    FOREIGN KEY (campaign_id) REFERENCES campaigns(id) ON DELETE CASCADE,
    FOREIGN KEY (donation_id) REFERENCES donations(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- ─────────────────────────────────────────────
-- SANDBOX GATEWAY STATE (zero-real-money local simulator only)
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS sandbox_payments (
    id                  INT AUTO_INCREMENT PRIMARY KEY,
    provider_order_id   VARCHAR(100) NOT NULL UNIQUE,
    provider_payment_id VARCHAR(100) NULL UNIQUE,
    provider_refund_id  VARCHAR(100) NULL,
    payment_method      VARCHAR(30) NOT NULL DEFAULT 'upi',
    amount_paise        BIGINT NOT NULL,
    currency            VARCHAR(3) NOT NULL DEFAULT 'INR',
    status              ENUM('created','pending','authorized','captured','failed','refunded') NOT NULL DEFAULT 'created',
    failure_reason      VARCHAR(255) NULL,
    created_at          TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    updated_at          TIMESTAMP NULL ON UPDATE CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- ─────────────────────────────────────────────
-- SEED: one working admin account
--   username: admin123
--   email:    admin@crowdfundpro.com
--   password: Admin@123   (CHANGE THIS after first login)
-- This hash was generated with werkzeug.security.generate_password_hash
-- and will verify correctly out of the box.
-- ─────────────────────────────────────────────
INSERT INTO users (username, email, password_hash, is_admin, profile_complete)
VALUES (
  'admin123',
  'admin@crowdfundpro.com',
  'scrypt:32768:8:1$ReerNL9oPQ7HU46q$1211135580c913cc770b0e1920a0f6f9c4b28b2f8effa5e576a4915eca31d376ee04a8bc8bf18b05010def452f4f6de05045c1a52d1a2368449f5af2dfdd83c1',
  TRUE,
  TRUE
) ON DUPLICATE KEY UPDATE username = username;
