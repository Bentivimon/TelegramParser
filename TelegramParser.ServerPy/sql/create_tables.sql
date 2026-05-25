CREATE TABLE Comments (
    Id BIGSERIAL PRIMARY KEY,
    ChannelUserName TEXT NOT NULL,
    PostId INTEGER NOT NULL,
    CommentId INTEGER NOT NULL,
    CommentDate TIMESTAMPTZ NOT NULL,
    CommentText TEXT NOT NULL,
    SenderId BIGINT NOT NULL,
    Country TEXT NOT NULL
);

CREATE INDEX idx_comments_country_sender ON Comments (Country, SenderId);
CREATE INDEX idx_comments_sender ON Comments (SenderId);
CREATE INDEX idx_comments_date ON Comments (CommentDate);

CREATE TABLE SenderCrossCountryStatistics (
    Id BIGSERIAL PRIMARY KEY,
    SenderId BIGINT NOT NULL UNIQUE,
    UaCommentsCount INTEGER NOT NULL,
    RuCommentsCount INTEGER NOT NULL
);