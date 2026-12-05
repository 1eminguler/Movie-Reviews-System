-- #30 Faz 4: profil fotoğrafı tablosu. Mevcut veritabanına bir kez uygulanır.
BEGIN;

CREATE TABLE IF NOT EXISTS user_avatars (
  user_id      INTEGER PRIMARY KEY REFERENCES users(id) ON DELETE CASCADE,
  content_type VARCHAR(20) NOT NULL
               CHECK (content_type IN ('image/jpeg', 'image/png', 'image/webp')),
  data         BYTEA NOT NULL CHECK (octet_length(data) BETWEEN 1 AND 2097152),
  updated_at   TIMESTAMPTZ NOT NULL DEFAULT now()
);

COMMIT;
