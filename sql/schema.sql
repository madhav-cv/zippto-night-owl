PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS customers (
    customer_id TEXT PRIMARY KEY,
    city TEXT NOT NULL,
    signup_date TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS stores (
    store_id TEXT PRIMARY KEY,
    city TEXT NOT NULL,
    night_enabled INTEGER NOT NULL CHECK (night_enabled IN (0, 1))
);

CREATE TABLE IF NOT EXISTS riders (
    rider_id TEXT PRIMARY KEY,
    city TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS experiment_assignment (
    customer_id TEXT PRIMARY KEY,
    experiment_group TEXT NOT NULL CHECK (experiment_group IN ('free_delivery', 'control')),
    assigned_at TEXT NOT NULL,
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id)
);

CREATE TABLE IF NOT EXISTS cost_rider_by_hour (
    hour INTEGER PRIMARY KEY CHECK (hour BETWEEN 0 AND 23),
    rider_cost_per_order REAL NOT NULL
);

CREATE TABLE IF NOT EXISTS cost_sheet (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    gross_margin_on_goods REAL NOT NULL,
    packaging_cost_per_order REAL NOT NULL,
    night_store_cost_per_store_per_night_inr REAL NOT NULL,
    notes TEXT
);

CREATE TABLE IF NOT EXISTS orders (
    order_id TEXT PRIMARY KEY,
    customer_id TEXT NOT NULL,
    store_id TEXT NOT NULL,
    rider_id TEXT NOT NULL,
    city TEXT NOT NULL,
    created_at TEXT NOT NULL,
    source_system TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('DELIVERED', 'REFUNDED', 'CANCELLED')),
    gmv REAL NOT NULL,
    discount REAL NOT NULL CHECK (discount >= 0),
    delivery_fee REAL NOT NULL CHECK (delivery_fee >= 0),
    promo_code TEXT,
    promised_minutes INTEGER,
    delivered_minutes REAL,
    is_test INTEGER NOT NULL CHECK (is_test IN (0, 1)),
    FOREIGN KEY (customer_id) REFERENCES customers(customer_id),
    FOREIGN KEY (store_id) REFERENCES stores(store_id),
    FOREIGN KEY (rider_id) REFERENCES riders(rider_id)
);

CREATE TABLE IF NOT EXISTS cleaning_metadata (
    metric TEXT PRIMARY KEY,
    value INTEGER NOT NULL
);

CREATE INDEX IF NOT EXISTS idx_orders_created_at ON orders(created_at);
CREATE INDEX IF NOT EXISTS idx_orders_status ON orders(status);
CREATE INDEX IF NOT EXISTS idx_orders_store_id ON orders(store_id);
CREATE INDEX IF NOT EXISTS idx_orders_customer_id ON orders(customer_id);
CREATE INDEX IF NOT EXISTS idx_orders_city ON orders(city);
