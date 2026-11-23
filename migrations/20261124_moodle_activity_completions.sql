CREATE TABLE IF NOT EXISTS moodle_activity_completions (
    user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
    activity_id INTEGER NOT NULL,
    completed_at TIMESTAMP WITH TIME ZONE NOT NULL,
    PRIMARY KEY (user_id, activity_id, completed_at)
);

CREATE INDEX IF NOT EXISTS ix_moodle_activity_completions_time
    ON moodle_activity_completions (completed_at, user_id);
