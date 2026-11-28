-- Schema for the campus second-hand trading platform.
-- All datetimes are stored as ISO-8601 text (local wall-clock time).
-- Enumerated values are stored as stable ASCII codes, never as labels.

PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS schema_meta (
    key   TEXT PRIMARY KEY,
    value TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS users (
    user_id       TEXT PRIMARY KEY,
    phone         TEXT NOT NULL UNIQUE,
    nickname      TEXT NOT NULL,
    role          TEXT NOT NULL CHECK (role IN ('buyer', 'seller', 'admin')),
    campus        TEXT,
    school        TEXT,
    is_certified  INTEGER NOT NULL DEFAULT 0 CHECK (is_certified IN (0, 1)),
    status        TEXT NOT NULL DEFAULT 'active' CHECK (status IN ('active', 'banned')),
    created_at    TEXT NOT NULL,
    last_login_at TEXT
);

CREATE TABLE IF NOT EXISTS verification_codes (
    code_id    INTEGER PRIMARY KEY AUTOINCREMENT,
    phone      TEXT NOT NULL,
    code_hash  TEXT NOT NULL,
    purpose    TEXT NOT NULL DEFAULT 'login',
    created_at TEXT NOT NULL,
    expires_at TEXT NOT NULL,
    consumed   INTEGER NOT NULL DEFAULT 0 CHECK (consumed IN (0, 1)),
    attempts   INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_codes_phone
    ON verification_codes (phone, purpose, created_at DESC);

CREATE TABLE IF NOT EXISTS products (
    product_id         TEXT PRIMARY KEY,
    seller_id          TEXT NOT NULL REFERENCES users (user_id),
    title              TEXT NOT NULL,
    price              REAL NOT NULL CHECK (price > 0),
    original_price     REAL CHECK (original_price IS NULL OR original_price > 0),
    description        TEXT NOT NULL,
    category           TEXT NOT NULL,
    item_condition     TEXT NOT NULL,
    campus             TEXT NOT NULL,
    school             TEXT NOT NULL,
    trade_location     TEXT NOT NULL,
    images             TEXT NOT NULL DEFAULT '[]',
    status             TEXT NOT NULL CHECK (
        status IN ('draft', 'pending', 'published', 'reserved', 'offline',
                   'violated', 'sold', 'disputed', 'deleted')
    ),
    reject_reason      TEXT,
    violation_reason   TEXT,
    view_count         INTEGER NOT NULL DEFAULT 0,
    created_at         TEXT NOT NULL,
    updated_at         TEXT NOT NULL,
    published_at       TEXT,
    deleted_at         TEXT
);

CREATE INDEX IF NOT EXISTS idx_products_seller ON products (seller_id, status);
CREATE INDEX IF NOT EXISTS idx_products_status ON products (status, published_at DESC);
CREATE INDEX IF NOT EXISTS idx_products_price ON products (price);
CREATE INDEX IF NOT EXISTS idx_products_category ON products (category, item_condition);

-- REQ-005: an edit of a live product waits here instead of unpublishing it.
CREATE TABLE IF NOT EXISTS product_revisions (
    revision_id    TEXT PRIMARY KEY,
    product_id     TEXT NOT NULL REFERENCES products (product_id),
    title          TEXT NOT NULL,
    price          REAL NOT NULL CHECK (price > 0),
    original_price REAL,
    description    TEXT NOT NULL,
    category       TEXT NOT NULL,
    item_condition TEXT NOT NULL,
    campus         TEXT NOT NULL,
    school         TEXT NOT NULL,
    trade_location TEXT NOT NULL,
    images         TEXT NOT NULL DEFAULT '[]',
    submitted_at   TEXT NOT NULL,
    UNIQUE (product_id)
);

CREATE TABLE IF NOT EXISTS favorites (
    user_id    TEXT NOT NULL REFERENCES users (user_id),
    product_id TEXT NOT NULL REFERENCES products (product_id),
    created_at TEXT NOT NULL,
    PRIMARY KEY (user_id, product_id)
);

CREATE INDEX IF NOT EXISTS idx_favorites_product ON favorites (product_id);

CREATE TABLE IF NOT EXISTS reservations (
    reservation_id TEXT PRIMARY KEY,
    product_id     TEXT NOT NULL REFERENCES products (product_id),
    buyer_id       TEXT NOT NULL REFERENCES users (user_id),
    status         TEXT NOT NULL CHECK (
        status IN ('pending', 'confirmed', 'cancelled', 'rejected', 'completed')
    ),
    note           TEXT NOT NULL DEFAULT '',
    created_at     TEXT NOT NULL,
    updated_at     TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_reservations_product ON reservations (product_id, status);
CREATE INDEX IF NOT EXISTS idx_reservations_buyer ON reservations (buyer_id, status);

-- REQ-015 / REQ-016: at most one confirmed reservation per product.
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_confirmed_reservation
    ON reservations (product_id) WHERE status = 'confirmed';

-- A buyer cannot hold two active applications for the same product.
CREATE UNIQUE INDEX IF NOT EXISTS idx_one_active_reservation_per_buyer
    ON reservations (product_id, buyer_id) WHERE status IN ('pending', 'confirmed');

CREATE TABLE IF NOT EXISTS trade_confirmations (
    product_id   TEXT NOT NULL REFERENCES products (product_id),
    user_id      TEXT NOT NULL REFERENCES users (user_id),
    role         TEXT NOT NULL CHECK (role IN ('buyer', 'seller')),
    confirmed_at TEXT NOT NULL,
    PRIMARY KEY (product_id, user_id)
);

CREATE TABLE IF NOT EXISTS notifications (
    notification_id         TEXT PRIMARY KEY,
    user_id                 TEXT NOT NULL REFERENCES users (user_id),
    kind                    TEXT NOT NULL,
    title                   TEXT NOT NULL,
    content                 TEXT NOT NULL,
    related_product_id      TEXT,
    related_conversation_id TEXT,
    is_read                 INTEGER NOT NULL DEFAULT 0 CHECK (is_read IN (0, 1)),
    is_important            INTEGER NOT NULL DEFAULT 0 CHECK (is_important IN (0, 1)),
    event_key               TEXT,
    created_at              TEXT NOT NULL,
    UNIQUE (user_id, event_key)
);

CREATE INDEX IF NOT EXISTS idx_notifications_user
    ON notifications (user_id, is_read, created_at DESC);

CREATE TABLE IF NOT EXISTS conversations (
    conversation_id TEXT PRIMARY KEY,
    product_id      TEXT NOT NULL REFERENCES products (product_id),
    buyer_id        TEXT NOT NULL REFERENCES users (user_id),
    seller_id       TEXT NOT NULL REFERENCES users (user_id),
    status          TEXT NOT NULL DEFAULT 'open' CHECK (status IN ('open', 'readonly')),
    created_at      TEXT NOT NULL,
    updated_at      TEXT NOT NULL,
    UNIQUE (product_id, buyer_id),
    CHECK (buyer_id <> seller_id)
);

CREATE INDEX IF NOT EXISTS idx_conversations_buyer ON conversations (buyer_id, updated_at DESC);
CREATE INDEX IF NOT EXISTS idx_conversations_seller ON conversations (seller_id, updated_at DESC);

CREATE TABLE IF NOT EXISTS messages (
    message_id      TEXT PRIMARY KEY,
    conversation_id TEXT NOT NULL REFERENCES conversations (conversation_id),
    sender_id       TEXT NOT NULL REFERENCES users (user_id),
    content         TEXT NOT NULL,
    created_at      TEXT NOT NULL,
    is_reported     INTEGER NOT NULL DEFAULT 0 CHECK (is_reported IN (0, 1))
);

CREATE INDEX IF NOT EXISTS idx_messages_conversation
    ON messages (conversation_id, created_at);

CREATE TABLE IF NOT EXISTS conversation_reads (
    conversation_id TEXT NOT NULL REFERENCES conversations (conversation_id),
    user_id         TEXT NOT NULL REFERENCES users (user_id),
    last_read_at    TEXT NOT NULL,
    PRIMARY KEY (conversation_id, user_id)
);

CREATE TABLE IF NOT EXISTS reports (
    report_id   TEXT PRIMARY KEY,
    reporter_id TEXT NOT NULL REFERENCES users (user_id),
    target_type TEXT NOT NULL CHECK (target_type IN ('product', 'message', 'user')),
    target_id   TEXT NOT NULL,
    product_id  TEXT,
    reason      TEXT NOT NULL,
    status      TEXT NOT NULL DEFAULT 'pending' CHECK (
        status IN ('pending', 'resolved', 'dismissed')
    ),
    handled_by  TEXT REFERENCES users (user_id),
    resolution  TEXT,
    created_at  TEXT NOT NULL,
    handled_at  TEXT
);

CREATE INDEX IF NOT EXISTS idx_reports_status ON reports (status, created_at DESC);

CREATE TABLE IF NOT EXISTS audit_logs (
    log_id          TEXT PRIMARY KEY,
    operator_id     TEXT NOT NULL,
    action          TEXT NOT NULL,
    target_type     TEXT NOT NULL,
    target_id       TEXT NOT NULL,
    before_state    TEXT,
    after_state     TEXT,
    reason          TEXT,
    ip_address      TEXT NOT NULL DEFAULT '127.0.0.1',
    result          TEXT NOT NULL,
    created_at      TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_audit_created ON audit_logs (created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_operator ON audit_logs (operator_id, created_at DESC);
CREATE INDEX IF NOT EXISTS idx_audit_target ON audit_logs (target_type, target_id);

-- REQ-017: audit records must not be modifiable once written.
CREATE TRIGGER IF NOT EXISTS trg_audit_no_update
BEFORE UPDATE ON audit_logs
BEGIN
    SELECT RAISE(ABORT, 'audit logs are append-only');
END;

CREATE TRIGGER IF NOT EXISTS trg_audit_no_delete
BEFORE DELETE ON audit_logs
BEGIN
    SELECT RAISE(ABORT, 'audit logs are append-only');
END;

CREATE TABLE IF NOT EXISTS product_view_logs (
    product_id TEXT NOT NULL REFERENCES products (product_id),
    viewer_key TEXT NOT NULL,
    viewed_at  TEXT NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_view_logs
    ON product_view_logs (product_id, viewer_key, viewed_at DESC);

INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('schema_version', '1');
