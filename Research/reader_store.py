"""Persistent hosted preferences and expiring OAuth metadata, separate from study data."""
from base64 import urlsafe_b64encode
from contextlib import contextmanager
import hashlib
import json
import re
import time

import httpx
from urllib.parse import urlsplit

from cryptography.fernet import Fernet


class NeonSQL:
    """Neon HTTP SQL transport. Each statement commits independently."""
    def __init__(self, url, host):
        self.endpoint = "https://api." + host.split(".", 1)[1] + "/sql"
        self.client = httpx.Client(timeout=20, trust_env=False, follow_redirects=False,
                                   headers={"Neon-Connection-String": url,
                                            "Neon-Raw-Text-Output": "true",
                                            "Neon-Array-Mode": "true"})

    def execute(self, sql, params=()):
        parts = sql.split("%s")
        if len(parts) != len(params)+1:
            raise ValueError("Incorrect parameter count")
        query = parts[0]+''.join(f"${i}"+part for i,part in enumerate(parts[1:],1))
        try:
            response = self.client.post(self.endpoint,json={"query":query,
                                       "params":[str(x) for x in params]})
            response.raise_for_status()
            rows = response.json()["rows"]
            return rows[0] if rows else None
        except (httpx.HTTPError, KeyError, ValueError) as exc:
            status = exc.response.status_code if isinstance(exc,httpx.HTTPStatusError) else type(exc).__name__
            raise RuntimeError(f"Berean database unavailable ({status}). Retry without resetting preferences.") from None


class ReaderStore:
    def __init__(self, url, secret):
        if not secret or len(secret) < 32:
            raise ValueError("Persistent storage requires a stable BEREAN_REGISTRATION")
        self.url = url
        host = urlsplit(url).hostname or ""
        self.neon = NeonSQL(url,host) if re.fullmatch(r"ep-[a-z0-9-]+\.[a-z0-9.-]+\.neon\.tech",host) else None
        key = hashlib.sha256(b"berean-reader-v1\0" + secret.encode()).digest()
        self.cipher = Fernet(urlsafe_b64encode(key))
        for attempt in range(3):
            try:
                with self.connection() as execute:
                    execute("""CREATE TABLE IF NOT EXISTS berean_readers (
                        kind text NOT NULL, id text NOT NULL, payload text NOT NULL,
                        expiry bigint, PRIMARY KEY (kind,id))""")
                break
            except RuntimeError:
                if attempt==2:
                    raise
                time.sleep(2**attempt)

    @contextmanager
    def connection(self):
        if self.neon:
            yield self.neon.execute
            return
        import psycopg
        try:
            local = urlsplit(self.url).hostname in ('localhost','127.0.0.1','::1')
            tls = {} if local else dict(sslmode='verify-full', sslrootcert='system')
            with psycopg.connect(self.url, connect_timeout=8, prepare_threshold=None, **tls) as db:
                db.execute("SET LOCAL statement_timeout = '5s'")
                def execute(sql, params=()):
                    cursor=db.execute(sql,params)
                    return cursor.fetchone() if cursor.description else None
                yield execute
        except (psycopg.Error, ValueError):
            raise RuntimeError("Berean storage unavailable. Retry without resetting preferences.") from None

    def put(self, kind, key, data, expiry=None):
        ident = hashlib.sha256(key.encode()).hexdigest()
        # OAuth authorization code expiry is a float even for whole seconds.
        # Neon text parameters must match PostgreSQL bigint syntax.
        if expiry is not None:
            expiry = int(expiry)
        sealed = self.cipher.encrypt(json.dumps([kind,ident,expiry,data]).encode()).decode()
        with self.connection() as execute:
            if kind == 'profile':
                execute("""INSERT INTO berean_readers(kind,id,payload) VALUES (%s,%s,%s)
                    ON CONFLICT (kind,id) DO UPDATE SET payload=excluded.payload""",
                    (kind,ident,sealed))
                return
            execute("DELETE FROM berean_readers WHERE expiry<=extract(epoch from now())")
            if int(execute("SELECT count(*) FROM berean_readers WHERE kind=%s",(kind,))[0])>=4096:
                raise RuntimeError("Too many active registrations")
            execute("INSERT INTO berean_readers VALUES (%s,%s,%s,%s)",(kind,ident,sealed,expiry))

    def get(self, kind, key, consume=False):
        ident = hashlib.sha256(key.encode()).hexdigest()
        sql = "DELETE FROM berean_readers" if consume else "SELECT payload,expiry FROM berean_readers"
        sql += " WHERE kind=%s AND id=%s AND (expiry IS NULL OR expiry>extract(epoch from now()))"
        if consume:
            sql += " RETURNING payload,expiry"
        with self.connection() as execute:
            row = execute(sql,(kind,ident))
            if row is None:
                return None
            category,owner,expiry,data = json.loads(self.cipher.decrypt(row[0].encode()))
            if (category,owner,expiry) != (kind,ident,int(row[1]) if row[1] is not None else None):
                raise RuntimeError("Invalid Berean record")
            return data
