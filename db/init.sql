-- Schema for the Electricity Consumption Tracker.
-- Safe to run many times: every statement uses IF NOT EXISTS.
-- The Flask app runs this file on startup (see app/db.py: init_db).

CREATE TABLE IF NOT EXISTS users (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    name          VARCHAR(100)  NOT NULL,
    email         VARCHAR(255)  NOT NULL UNIQUE,
    password_hash VARCHAR(255)  NOT NULL,
    role          ENUM('user', 'admin') NOT NULL DEFAULT 'user',
    created_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS appliances (
    id      INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT          NOT NULL,
    name    VARCHAR(100) NOT NULL,
    room    VARCHAR(100) NULL,
    UNIQUE KEY uq_appliance_user_name (user_id, name),
    CONSTRAINT fk_appliances_user FOREIGN KEY (user_id)
        REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS readings (
    id           INT AUTO_INCREMENT PRIMARY KEY,
    user_id      INT            NOT NULL,
    appliance_id INT            NULL,
    timestamp    DATETIME       NOT NULL,
    kwh          DECIMAL(10, 3) NOT NULL,
    source       ENUM('manual', 'simulated', '3d') NOT NULL DEFAULT 'manual',
    created_at   DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_readings_user_time (user_id, timestamp),
    CONSTRAINT fk_readings_user FOREIGN KEY (user_id)
        REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT fk_readings_appliance FOREIGN KEY (appliance_id)
        REFERENCES appliances (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
