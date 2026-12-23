CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS cases (
  id bigserial PRIMARY KEY, title text NOT NULL, description text NOT NULL DEFAULT '',
  status text NOT NULL DEFAULT 'open' CHECK (status IN ('open','closed')),
  report text, report_at timestamptz, created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS evidence (
  id bigserial PRIMARY KEY, case_id bigint NOT NULL REFERENCES cases ON DELETE CASCADE,
  source text NOT NULL, source_url text, title text NOT NULL, content text NOT NULL,
  content_hash text NOT NULL, captured_at timestamptz NOT NULL DEFAULT now(),
  UNIQUE (case_id, content_hash));

CREATE TABLE IF NOT EXISTS entities (
  id bigserial PRIMARY KEY, case_id bigint NOT NULL REFERENCES cases ON DELETE CASCADE,
  type text NOT NULL, name text NOT NULL, props jsonb NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now(), UNIQUE (case_id, type, name));

CREATE TABLE IF NOT EXISTS relations (
  id bigserial PRIMARY KEY, type text NOT NULL,
  src bigint NOT NULL REFERENCES entities ON DELETE CASCADE,
  dst bigint NOT NULL REFERENCES entities ON DELETE CASCADE,
  evidence_id bigint NOT NULL REFERENCES evidence ON DELETE CASCADE,
  created_at timestamptz NOT NULL DEFAULT now(), UNIQUE (type, src, dst));

CREATE TABLE IF NOT EXISTS images (
  id bigserial PRIMARY KEY, sha256 text NOT NULL UNIQUE, image_url text, page_url text,
  domain text NOT NULL DEFAULT 'local', category text NOT NULL DEFAULT 'web', title text NOT NULL DEFAULT '',
  created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS faces (
  id bigserial PRIMARY KEY, image_id bigint NOT NULL REFERENCES images ON DELETE CASCADE,
  quality text NOT NULL, age int, sex text, thumb bytea NOT NULL, embedding vector(512) NOT NULL);
CREATE INDEX IF NOT EXISTS faces_vec ON faces USING hnsw (embedding vector_cosine_ops);

CREATE TABLE IF NOT EXISTS optouts (
  id bigserial PRIMARY KEY, note text NOT NULL DEFAULT '', embedding vector(512) NOT NULL,
  created_at timestamptz NOT NULL DEFAULT now());

-- query_vec and query_thumb are cleared after 48 hours
CREATE TABLE IF NOT EXISTS face_searches (
  id bigserial PRIMARY KEY, case_id bigint NOT NULL REFERENCES cases ON DELETE CASCADE,
  basis text NOT NULL CHECK (basis IN ('self','consent','public_figure','legal')),
  basis_note text NOT NULL DEFAULT '', providers text[] NOT NULL,
  query_vec vector(512), query_thumb bytea, warnings text[] NOT NULL DEFAULT '{}',
  created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS face_hits (
  id bigserial PRIMARY KEY, search_id bigint NOT NULL REFERENCES face_searches ON DELETE CASCADE,
  provider text NOT NULL, ref text NOT NULL, score real NOT NULL, page_url text, image_url text,
  domain text NOT NULL DEFAULT '', category text NOT NULL DEFAULT 'web', title text NOT NULL DEFAULT '',
  thumb bytea, meta jsonb NOT NULL DEFAULT '{}', found_at timestamptz NOT NULL DEFAULT now(),
  status text NOT NULL DEFAULT 'candidate' CHECK (status IN ('candidate','confirmed','rejected','hidden')),
  UNIQUE (search_id, provider, ref));

CREATE TABLE IF NOT EXISTS crawl_jobs (
  id bigserial PRIMARY KEY, case_id bigint NOT NULL REFERENCES cases ON DELETE CASCADE,
  url text NOT NULL, max_pages int NOT NULL, status text NOT NULL DEFAULT 'queued',
  pages int NOT NULL DEFAULT 0, faces int NOT NULL DEFAULT 0, error text,
  created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS posts (
  id bigserial PRIMARY KEY, network text NOT NULL, url text NOT NULL, author text NOT NULL DEFAULT '',
  text text NOT NULL, hashtags text[] NOT NULL DEFAULT '{}', published_at timestamptz,
  likes int NOT NULL DEFAULT 0, shares int NOT NULL DEFAULT 0, replies int NOT NULL DEFAULT 0,
  sentiment text, fetched_at timestamptz NOT NULL DEFAULT now(), UNIQUE (network, url));

CREATE TABLE IF NOT EXISTS monitors (
  id bigserial PRIMARY KEY, case_id bigint NOT NULL REFERENCES cases ON DELETE CASCADE,
  kind text NOT NULL CHECK (kind IN ('keyword','face')), name text NOT NULL,
  query text NOT NULL DEFAULT '', networks text[] NOT NULL DEFAULT '{}',
  face_vec vector(512), basis text, seed_url text, interval_min int NOT NULL DEFAULT 60,
  active boolean NOT NULL DEFAULT true, last_run timestamptz, last_error text,
  created_at timestamptz NOT NULL DEFAULT now(),
  CHECK (kind <> 'face' OR (face_vec IS NOT NULL AND basis IN ('self','consent'))));

CREATE TABLE IF NOT EXISTS alerts (
  id bigserial PRIMARY KEY, monitor_id bigint NOT NULL REFERENCES monitors ON DELETE CASCADE,
  ref text NOT NULL, title text NOT NULL, url text, read boolean NOT NULL DEFAULT false,
  created_at timestamptz NOT NULL DEFAULT now(), UNIQUE (monitor_id, ref));

CREATE TABLE IF NOT EXISTS craft (
  kind text NOT NULL CHECK (kind IN ('air','sea')), ident text NOT NULL, name text NOT NULL DEFAULT '',
  model text NOT NULL DEFAULT '', military boolean NOT NULL DEFAULT false, squawk text,
  destination text, lat double precision NOT NULL, lon double precision NOT NULL,
  alt int, speed real, course real, seen_at timestamptz NOT NULL, PRIMARY KEY (kind, ident));
CREATE INDEX IF NOT EXISTS craft_seen ON craft (seen_at);

CREATE TABLE IF NOT EXISTS tracks (
  kind text NOT NULL, ident text NOT NULL, ts timestamptz NOT NULL,
  lat double precision NOT NULL, lon double precision NOT NULL, alt int, speed real, course real,
  PRIMARY KEY (kind, ident, ts));
CREATE INDEX IF NOT EXISTS tracks_ts ON tracks (ts);

CREATE TABLE IF NOT EXISTS agent_runs (
  id bigserial PRIMARY KEY, case_id bigint NOT NULL REFERENCES cases ON DELETE CASCADE,
  request text NOT NULL, goal jsonb, steps jsonb NOT NULL DEFAULT '[]', violations jsonb NOT NULL DEFAULT '[]',
  status text NOT NULL DEFAULT 'planning', answer text, proposals jsonb NOT NULL DEFAULT '[]', error text,
  created_at timestamptz NOT NULL DEFAULT now());

CREATE TABLE IF NOT EXISTS audit (
  id bigserial PRIMARY KEY, ts timestamptz NOT NULL DEFAULT now(), action text NOT NULL, detail jsonb NOT NULL DEFAULT '{}');

-- Only the hash of a deleted photo is kept, so a new crawl cannot bring it back
ALTER TABLE images ADD COLUMN IF NOT EXISTS deleted boolean NOT NULL DEFAULT false;
-- Whether the first successful run has set the baseline
ALTER TABLE monitors ADD COLUMN IF NOT EXISTS baselined boolean NOT NULL DEFAULT false;
-- Data source of the last position, needed for attribution
ALTER TABLE craft ADD COLUMN IF NOT EXISTS source text NOT NULL DEFAULT '';

CREATE OR REPLACE FUNCTION audit_readonly() RETURNS trigger LANGUAGE plpgsql AS
$$ BEGIN RAISE EXCEPTION 'the audit log cannot be changed'; END $$;
CREATE OR REPLACE TRIGGER audit_guard BEFORE UPDATE OR DELETE ON audit
  FOR EACH ROW EXECUTE FUNCTION audit_readonly();
