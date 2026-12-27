"""Persistent hosted preferences and expiring OAuth metadata, separate from study data."""
from base64 import urlsafe_b64encode
from contextlib import contextmanager
import hashlib
import json
from urllib.parse import urlsplit

from cryptography.fernet import Fernet


class ReaderStore:
    def __init__(self, url, secret):
        if not secret or len(secret) < 32:
            raise ValueError("Persistent storage requires a stable BEREAN_REGISTRATION")
        self.url = url
        key = hashlib.sha256(b"berean-reader-v1\0" + secret.encode()).digest()
        self.cipher = Fernet(urlsafe_b64encode(key))
        with self.connection() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS berean_readers (
                kind text NOT NULL, id text NOT NULL, payload text NOT NULL,
                expiry bigint, PRIMARY KEY (kind,id))""")

    @contextmanager
    def connection(self):
        import psycopg
        try:
            local = urlsplit(self.url).hostname in ('localhost','127.0.0.1','::1')
            tls = {} if local else dict(sslmode='verify-full', sslrootcert='system')
            with psycopg.connect(self.url, connect_timeout=8, prepare_threshold=None, **tls) as db:
                db.execute("SET LOCAL statement_timeout = '5s'")
                yield db
        except (psycopg.Error, ValueError):
            raise RuntimeError("Berean storage unavailable. Retry without resetting preferences.") from None

    def put(self, kind, key, data, expiry=None):
        ident = hashlib.sha256(key.encode()).hexdigest()
        sealed = self.cipher.encrypt(json.dumps([kind,ident,expiry,data]).encode()).decode()
        with self.connection() as db:
            if kind == 'profile':
                db.execute("""INSERT INTO berean_readers(kind,id,payload) VALUES (%s,%s,%s)
                    ON CONFLICT (kind,id) DO UPDATE SET payload=excluded.payload""",
                    (kind,ident,sealed))
                return
            db.execute("DELETE FROM berean_readers WHERE expiry<=extract(epoch from now())")
            if db.execute("SELECT count(*) FROM berean_readers WHERE kind=%s",(kind,)).fetchone()[0]>=4096:
                raise RuntimeError("Too many active registrations")
            db.execute("INSERT INTO berean_readers VALUES (%s,%s,%s,%s)",(kind,ident,sealed,expiry))

    def get(self, kind, key, consume=False):
        ident = hashlib.sha256(key.encode()).hexdigest()
        sql = "DELETE FROM berean_readers" if consume else "SELECT payload,expiry FROM berean_readers"
        sql += " WHERE kind=%s AND id=%s AND (expiry IS NULL OR expiry>extract(epoch from now()))"
        if consume:
            sql += " RETURNING payload,expiry"
        with self.connection() as db:
            row = db.execute(sql,(kind,ident)).fetchone()
            if row is None:
                return None
            category,owner,expiry,data = json.loads(self.cipher.decrypt(row[0].encode()))
            if (category,owner,expiry) != (kind,ident,row[1]):
                raise RuntimeError("Invalid Berean record")
            return data
