PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS sites (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    name TEXT NOT NULL,
    address TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    username TEXT NOT NULL UNIQUE COLLATE NOCASE,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL DEFAULT '',
    password_hash TEXT NOT NULL,
    role TEXT NOT NULL CHECK (role IN ('admin', 'receptionist', 'host', 'security')),
    department TEXT NOT NULL DEFAULT '',
    active INTEGER NOT NULL DEFAULT 1 CHECK (active IN (0, 1)),
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS guests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    full_name TEXT NOT NULL,
    phone TEXT NOT NULL,
    email TEXT NOT NULL DEFAULT '',
    organization TEXT NOT NULL DEFAULT '',
    document_type TEXT NOT NULL DEFAULT 'cccd' CHECK (document_type IN ('cccd', 'passport')),
    document_last4 TEXT NOT NULL DEFAULT '' CHECK (document_last4 = '' OR (length(document_last4) = 4 AND document_last4 NOT GLOB '*[^0-9]*')),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS visit_requests (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    guest_id INTEGER NOT NULL REFERENCES guests(id) ON DELETE RESTRICT,
    site_id INTEGER NOT NULL REFERENCES sites(id) ON DELETE RESTRICT,
    host_user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE RESTRICT,
    purpose TEXT NOT NULL,
    access_area TEXT NOT NULL DEFAULT '',
    visitor_count INTEGER NOT NULL DEFAULT 1 CHECK (visitor_count BETWEEN 1 AND 1000),
    scheduled_start TEXT NOT NULL,
    scheduled_end TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'pending'
        CHECK (status IN ('pending', 'approved', 'rejected', 'cancelled', 'checked_in', 'checked_out', 'expired')),
    source TEXT NOT NULL DEFAULT 'staff' CHECK (source IN ('staff', 'kiosk')),
    created_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    approved_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    approved_at TEXT,
    rejection_reason TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS qr_tokens (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visit_request_id INTEGER NOT NULL UNIQUE REFERENCES visit_requests(id) ON DELETE CASCADE,
    token_hash TEXT NOT NULL UNIQUE,
    issued_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    revoked_at TEXT
);

CREATE TABLE IF NOT EXISTS visit_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    visit_request_id INTEGER NOT NULL REFERENCES visit_requests(id) ON DELETE RESTRICT,
    event_type TEXT NOT NULL CHECK (event_type IN ('check_in', 'check_out')),
    event_at TEXT NOT NULL,
    recorded_by_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    device_name TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS audit_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    actor_user_id INTEGER REFERENCES users(id) ON DELETE SET NULL,
    action TEXT NOT NULL,
    entity_type TEXT NOT NULL,
    entity_id INTEGER,
    details TEXT NOT NULL DEFAULT '',
    created_at TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_visits_status_start ON visit_requests(status, scheduled_start);
CREATE INDEX IF NOT EXISTS idx_visits_host ON visit_requests(host_user_id, scheduled_start);
CREATE INDEX IF NOT EXISTS idx_visits_site_status_start ON visit_requests(site_id, status, scheduled_start);
CREATE INDEX IF NOT EXISTS idx_visits_created_at ON visit_requests(created_at);
CREATE INDEX IF NOT EXISTS idx_visit_events_request_time ON visit_events(visit_request_id, event_at);
CREATE INDEX IF NOT EXISTS idx_visit_events_type_time ON visit_events(event_type, event_at);
CREATE INDEX IF NOT EXISTS idx_guests_phone ON guests(phone);
CREATE INDEX IF NOT EXISTS idx_guests_name ON guests(full_name COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_guests_organization ON guests(organization COLLATE NOCASE);
CREATE INDEX IF NOT EXISTS idx_users_role_active ON users(role, active, full_name COLLATE NOCASE);
