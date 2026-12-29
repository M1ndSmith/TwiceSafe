CREATE TABLE tickets (id INTEGER PRIMARY KEY, title TEXT NOT NULL);
CREATE TABLE records (
  key TEXT PRIMARY KEY,
  args_hash TEXT NOT NULL,
  result_json TEXT NOT NULL,
  created_at REAL NOT NULL
);
