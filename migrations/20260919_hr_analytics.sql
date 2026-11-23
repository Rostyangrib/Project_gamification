-- Reproducible, non-destructive HR analytics migration.
ALTER TABLE users ADD COLUMN IF NOT EXISTS position VARCHAR(120);
ALTER TABLE users ADD COLUMN IF NOT EXISTS grade VARCHAR(64);
ALTER TABLE users ADD COLUMN IF NOT EXISTS manager_id INTEGER REFERENCES users(id);
ALTER TABLE users ADD COLUMN IF NOT EXISTS employment_started_at TIMESTAMPTZ;
ALTER TABLE users ADD COLUMN IF NOT EXISTS employment_ended_at TIMESTAMPTZ;
ALTER TABLE users ADD COLUMN IF NOT EXISTS absence_until TIMESTAMPTZ;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS is_archived BOOLEAN NOT NULL DEFAULT false;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS reopened_count INTEGER NOT NULL DEFAULT 0;
ALTER TABLE tasks ADD COLUMN IF NOT EXISTS started_at TIMESTAMPTZ;
CREATE INDEX IF NOT EXISTS ix_users_manager_id ON users(manager_id);
CREATE INDEX IF NOT EXISTS ix_users_hr_scope ON users(department, position, grade) WHERE is_active = true;
CREATE INDEX IF NOT EXISTS ix_tasks_hr_period ON tasks(due_date, user_id, status_id) WHERE is_archived = false;
CREATE INDEX IF NOT EXISTS ix_tasks_completed_at ON tasks(completed_at);

-- New tables are declared in database.py and created idempotently through
-- Base.metadata.create_all before this compatibility migration is applied.
