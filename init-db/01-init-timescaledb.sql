-- Enable TimescaleDB Extension
CREATE EXTENSION IF NOT EXISTS timescaledb CASCADE;

-- 1. Telemetry Readings Hypertable (Time-Series)
CREATE TABLE IF NOT EXISTS telemetry_readings (
    time TIMESTAMPTZ NOT NULL,
    room_id VARCHAR(50) NOT NULL,
    device_id VARCHAR(50) NOT NULL,
    metric VARCHAR(50) NOT NULL,
    value DOUBLE PRECISION NOT NULL,
    unit VARCHAR(20) NOT NULL
);
SELECT create_hypertable('telemetry_readings', 'time', if_not_exists => TRUE);

-- 2. Access Logs Hypertable (Time-Series)
CREATE TABLE IF NOT EXISTS access_logs (
    time TIMESTAMPTZ NOT NULL,
    gate_id VARCHAR(50) NOT NULL,
    card_id_hash VARCHAR(100) NOT NULL,
    direction VARCHAR(10) NOT NULL,
    user_type VARCHAR(50) NOT NULL,
    deny_reason VARCHAR(100)
);
SELECT create_hypertable('access_logs', 'time', if_not_exists => TRUE);

-- 3. Business Alerts & Policies
CREATE TABLE IF NOT EXISTS business_alerts (
    time TIMESTAMPTZ NOT NULL,
    alert_id VARCHAR(50) PRIMARY KEY,
    alert_type VARCHAR(50) NOT NULL,
    location VARCHAR(50) NOT NULL,
    severity VARCHAR(20) NOT NULL,
    status VARCHAR(20) NOT NULL DEFAULT 'ACTIVE'
);

-- 4. Anomaly Events
CREATE TABLE IF NOT EXISTS anomaly_events (
    time TIMESTAMPTZ NOT NULL,
    event_id VARCHAR(100) PRIMARY KEY,
    event_type VARCHAR(50) NOT NULL,
    confidence DOUBLE PRECISION,
    location VARCHAR(50),
    details JSONB
);

-- Seed initial mock data for immediate querying
INSERT INTO telemetry_readings (time, room_id, device_id, metric, value, unit) VALUES
(NOW() - INTERVAL '1 hour', 'ROOM-101', 'SENSOR-001', 'temperature', 28.5, 'celsius'),
(NOW() - INTERVAL '30 minutes', 'ROOM-101', 'SENSOR-001', 'temperature', 29.0, 'celsius'),
(NOW() - INTERVAL '1 hour', 'ROOM-102', 'SENSOR-002', 'temperature', 26.2, 'celsius'),
(NOW() - INTERVAL '1 hour', 'ROOM-201', 'SENSOR-003', 'temperature', 29.1, 'celsius');

INSERT INTO access_logs (time, gate_id, card_id_hash, direction, user_type, deny_reason) VALUES
(NOW() - INTERVAL '2 hours', 'GATE-01', 'sha256:abc1234', 'IN', 'student', NULL),
(NOW() - INTERVAL '1 hour', 'GATE-01', 'sha256:def5678', 'IN', 'student', NULL),
(NOW() - INTERVAL '30 minutes', 'GATE-01', 'sha256:ghi9012', 'OUT', 'student', NULL);

INSERT INTO business_alerts (time, alert_id, alert_type, location, severity, status) VALUES
(NOW() - INTERVAL '2 hours', 'ALT-INIT-001', 'CAPACITY_LIMIT', 'BUILDING-A', 'MEDIUM', 'ACTIVE'),
(NOW() - INTERVAL '1 hour', 'ALT-INIT-002', 'CURFEW_ALERT', 'GATE-01', 'HIGH', 'RESOLVED')
ON CONFLICT (alert_id) DO NOTHING;

INSERT INTO anomaly_events (time, event_id, event_type, confidence, location, details) VALUES
(NOW() - INTERVAL '2 hours', 'anom-init-001', 'SECURITY_ALERT', 0.95, 'GATE-01', '{"reason": "UNAUTHORIZED_CARD"}'),
(NOW() - INTERVAL '1 hour', 'anom-init-002', 'MOTION_DETECTED', 0.92, 'A101', '{"camera_id": "CAM-A101-01"}')
ON CONFLICT (event_id) DO NOTHING;
