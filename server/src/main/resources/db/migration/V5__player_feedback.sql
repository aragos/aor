-- Feedback is a point-in-time record and remains available after the game is closed or purged.
CREATE TABLE feedback_reports (
    id uuid PRIMARY KEY,
    created_at bigint NOT NULL,
    reviewed boolean NOT NULL,
    summary jsonb NOT NULL,
    game_log jsonb NOT NULL,
    image bytea
);

CREATE INDEX feedback_reports_newest ON feedback_reports (created_at DESC, id DESC);
CREATE INDEX feedback_reports_waiting ON feedback_reports (created_at DESC, id DESC) WHERE NOT reviewed;

-- Lock this row to serialize review/submit transitions and delivery leases across servers.
CREATE TABLE feedback_queue (
    singleton boolean PRIMARY KEY CHECK (singleton),
    delivery jsonb
);
INSERT INTO feedback_queue (singleton) VALUES (true);
