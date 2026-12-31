-- Run once in the Neon SQL editor as the owner, after replacing the password.
-- The API then connects as goalgullak_app, which can read and write rows but cannot
-- create, alter or drop tables. Migrations keep using the owner's connection string.

CREATE ROLE goalgullak_app LOGIN PASSWORD 'replace-with-a-long-random-password';

GRANT USAGE ON SCHEMA public TO goalgullak_app;
GRANT SELECT, INSERT, UPDATE, DELETE ON ALL TABLES IN SCHEMA public TO goalgullak_app;

-- Cover tables that later migrations add.
ALTER DEFAULT PRIVILEGES IN SCHEMA public
  GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO goalgullak_app;

-- The app never needs to touch migration history.
REVOKE INSERT, UPDATE, DELETE ON TABLE alembic_version FROM goalgullak_app;
