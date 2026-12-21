CREATE EXTENSION IF NOT EXISTS vector;

CREATE TABLE IF NOT EXISTS documents (
    id             TEXT PRIMARY KEY,          -- e.g. 'pp-35-2021'
    type           TEXT NOT NULL,             -- UU, PP, ...
    number         INT  NOT NULL,
    year           INT  NOT NULL,
    title          TEXT NOT NULL,
    status         TEXT NOT NULL,             -- 'berlaku' | 'dicabut'
    amends         TEXT[] NOT NULL DEFAULT '{}',
    amended_by     TEXT[] NOT NULL DEFAULT '{}',
    detail_url     TEXT
);

CREATE TABLE IF NOT EXISTS chunks (
    chunk_id               TEXT PRIMARY KEY,
    doc_id                 TEXT NOT NULL REFERENCES documents(id) ON DELETE CASCADE,
    section                TEXT NOT NULL,     -- pembukaan | batang_tubuh | penjelasan
    pasal                  TEXT,
    bab                    TEXT,
    bab_title              TEXT,
    bagian                 TEXT,
    page_start             INT,
    page_end               INT,
    context                TEXT NOT NULL,
    text                   TEXT NOT NULL,
    amendment_instruction  TEXT,
    superseded_by          TEXT REFERENCES documents(id),  -- set when a later amendment restates this Pasal
    embedding              vector(384),       -- intfloat/multilingual-e5-small (see hrcopilot/config.py)
    -- Keyword side of hybrid search. The Indonesian Snowball stemmer maps
    -- "pekerjaan", "dipekerjakan" and "bekerja" toward a common stem.
    tsv tsvector GENERATED ALWAYS AS (
        setweight(to_tsvector('indonesian', coalesce(context, '')), 'B') ||
        setweight(to_tsvector('indonesian', coalesce(amendment_instruction, '')), 'B') ||
        setweight(to_tsvector('indonesian', text), 'A')
    ) STORED
);

CREATE INDEX IF NOT EXISTS chunks_embedding_hnsw ON chunks USING hnsw (embedding vector_cosine_ops);
CREATE INDEX IF NOT EXISTS chunks_tsv_gin ON chunks USING gin (tsv);
CREATE INDEX IF NOT EXISTS chunks_doc_id ON chunks (doc_id);
