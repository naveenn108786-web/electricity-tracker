-- Schema for the Electricity Consumption Tracker.
-- Safe to run many times: every statement uses IF NOT EXISTS.
-- The Flask app runs this file on startup (see app/db.py: init_db).

CREATE TABLE IF NOT EXISTS users (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    name          VARCHAR(100)  NOT NULL,
    email         VARCHAR(255)  NOT NULL UNIQUE,
    password_hash VARCHAR(255)  NOT NULL,
    role          ENUM('user', 'admin') NOT NULL DEFAULT 'user',
    is_active     BOOLEAN       NOT NULL DEFAULT TRUE,
    created_at    DATETIME      NOT NULL DEFAULT CURRENT_TIMESTAMP
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS appliances (
    id      INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT          NOT NULL,
    name    VARCHAR(100) NOT NULL,
    room    VARCHAR(100) NULL,
    scene   VARCHAR(20)  NULL,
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
    source       ENUM('manual', 'simulated', '3d', '3d-office', '3d-factory', 'import') NOT NULL DEFAULT 'manual',
    created_at   DATETIME       NOT NULL DEFAULT CURRENT_TIMESTAMP,
    INDEX idx_readings_user_time (user_id, timestamp),
    CONSTRAINT fk_readings_user FOREIGN KEY (user_id)
        REFERENCES users (id) ON DELETE CASCADE,
    CONSTRAINT fk_readings_appliance FOREIGN KEY (appliance_id)
        REFERENCES appliances (id) ON DELETE SET NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Slab tariff. Units above from_unit and up to to_unit are charged at rate
-- (Rs per kWh). to_unit NULL means "and above". Edit them on the Tariff page.
CREATE TABLE IF NOT EXISTS tariff_slabs (
    id        INT AUTO_INCREMENT PRIMARY KEY,
    from_unit DECIMAL(10, 2) NOT NULL,
    to_unit   DECIMAL(10, 2) NULL,
    rate      DECIMAL(8, 2)  NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- Default domestic slab rates (typical Indian residential tariff, Rs/kWh).
-- Only inserted when the table is empty, so your edits are never overwritten.
INSERT INTO tariff_slabs (from_unit, to_unit, rate)
SELECT * FROM (
    SELECT 0 AS from_unit, 100 AS to_unit, 3.00 AS rate
    UNION ALL SELECT 100, 200, 4.50
    UNION ALL SELECT 200, 300, 6.00
    UNION ALL SELECT 300, 500, 7.50
    UNION ALL SELECT 500, NULL, 9.00
) AS defaults
WHERE NOT EXISTS (SELECT 1 FROM tariff_slabs);

CREATE TABLE IF NOT EXISTS limits (
    user_id     INT PRIMARY KEY,
    daily_kwh   DECIMAL(10, 3) NULL,
    monthly_kwh DECIMAL(10, 3) NULL,
    CONSTRAINT fk_limits_user FOREIGN KEY (user_id)
        REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- kind + period make sure each limit raises at most one alert per day/month.
CREATE TABLE IF NOT EXISTS alerts (
    id         INT AUTO_INCREMENT PRIMARY KEY,
    user_id    INT          NOT NULL,
    kind       ENUM('daily', 'monthly') NOT NULL,
    period     VARCHAR(10)  NOT NULL,
    message    VARCHAR(255) NOT NULL,
    used_kwh   DECIMAL(10,3) NULL,
    limit_kwh  DECIMAL(10,3) NULL,
    created_at DATETIME     NOT NULL DEFAULT CURRENT_TIMESTAMP,
    seen       BOOLEAN      NOT NULL DEFAULT FALSE,
    UNIQUE KEY uq_alert_once (user_id, kind, period),
    INDEX idx_alerts_user_seen (user_id, seen),
    CONSTRAINT fk_alerts_user FOREIGN KEY (user_id)
        REFERENCES users (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

-- 3D simulator scenes (house, office, factory) and their appliance catalog.
-- Rows are kept in sync with app/scenes.py when the app starts.
CREATE TABLE IF NOT EXISTS scenes (
    id        INT AUTO_INCREMENT PRIMARY KEY,
    scene_key VARCHAR(20)  NOT NULL UNIQUE,
    name      VARCHAR(50)  NOT NULL,
    type      ENUM('house', 'office', 'factory') NOT NULL,
    source    VARCHAR(20)  NOT NULL
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;

CREATE TABLE IF NOT EXISTS scene_appliances (
    id            INT AUTO_INCREMENT PRIMARY KEY,
    scene_id      INT          NOT NULL,
    appliance_key VARCHAR(30)  NOT NULL,
    name          VARCHAR(100) NOT NULL,
    room          VARCHAR(100) NULL,
    watts         INT          NOT NULL,
    UNIQUE KEY uq_scene_appliance (scene_id, appliance_key),
    CONSTRAINT fk_scene_appliances_scene FOREIGN KEY (scene_id)
        REFERENCES scenes (id) ON DELETE CASCADE
) ENGINE=InnoDB DEFAULT CHARSET=utf8mb4;
