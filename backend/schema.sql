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
    profile_complete  BOOLEAN      NOT NULL DEFAULT FALSE,
    created_at        TIMESTAMP    NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB;

-- ─────────────────────────────────────────────
-- KEYSTROKE BIOMETRICS
-- ─────────────────────────────────────────────
-- One baseline profile per user, built from their registration typing sample
-- and refined slightly on every successful login.
CREATE TABLE IF NOT EXISTS keystroke_profiles (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    user_id           INT NOT NULL UNIQUE,
    avg_dwell_ms      FLOAT NOT NULL,   -- avg key press duration
    avg_flight_ms     FLOAT NOT NULL,   -- avg time between keys
    avg_total_ms      FLOAT NOT NULL,   -- avg total typing time
    sample_count      INT   NOT NULL DEFAULT 1,
    updated_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP ON UPDATE CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- Every login/register attempt's keystroke sample + PoW proof, for the
-- admin "Keystroke Activity (Proof of Work)" log. Never stores raw password
-- characters - only key codes/timings and the resulting SHA-256 PoW hash.
CREATE TABLE IF NOT EXISTS keystroke_logs (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    user_id           INT NULL,
    email_attempt     VARCHAR(120),
    event_type        VARCHAR(20) NOT NULL,   -- 'register' | 'login'
    page              VARCHAR(50) NOT NULL,
    key_count         INT NOT NULL,
    avg_dwell_ms      FLOAT,
    avg_flight_ms     FLOAT,
    distance_score    FLOAT,
    is_suspicious     BOOLEAN NOT NULL DEFAULT FALSE,
    pow_hash          VARCHAR(64) NOT NULL,
    pow_nonce         INT NOT NULL,
    created_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE SET NULL
) ENGINE=InnoDB;

-- Active 6-hour blocks triggered by suspicious keystroke behaviour on login.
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
    creator_id        INT NOT NULL,
    status            ENUM('pending','approved','rejected') NOT NULL DEFAULT 'pending',
    is_active         BOOLEAN NOT NULL DEFAULT TRUE,
    created_at        TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    reviewed_at       TIMESTAMP NULL,
    FOREIGN KEY (creator_id) REFERENCES users(id) ON DELETE CASCADE
) ENGINE=InnoDB;

-- ─────────────────────────────────────────────
-- DONATIONS
-- ─────────────────────────────────────────────
CREATE TABLE IF NOT EXISTS donations (
    id                INT AUTO_INCREMENT PRIMARY KEY,
    amount            DECIMAL(12,2) NOT NULL,
    campaign_id       INT NOT NULL,
    donor_id          INT NOT NULL,
    is_suspicious     BOOLEAN NOT NULL DEFAULT FALSE,
    anomaly_score     FLOAT,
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
