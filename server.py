#!/usr/bin/env python3
"""ERD Studio Lokal — Server API terpusat dengan penyimpanan SQLite (WAL)."""

import json
import os
import re
import sqlite3
import threading
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

APP_DIR = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("ERD_DATA_DIR", "/data"))
DB_PATH = DATA_DIR / "erd.db"
HOST = os.environ.get("ERD_HOST", "0.0.0.0")
PORT = int(os.environ.get("ERD_PORT", "8081"))

DB_LOCK = threading.Lock()


def now_iso() -> str:
    return datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds")


def get_conn() -> sqlite3.Connection:
    conn = sqlite3.connect(str(DB_PATH), timeout=15)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.execute("PRAGMA journal_mode = WAL;")
    return conn


def init_db() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    with DB_LOCK, get_conn() as conn:
        conn.executescript(
            """
            CREATE TABLE IF NOT EXISTS diagrams (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                slug TEXT UNIQUE NOT NULL,
                title TEXT NOT NULL,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            );

            CREATE TABLE IF NOT EXISTS erd_tables (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                diagram_id INTEGER NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
                schema_name TEXT NOT NULL,
                table_name TEXT NOT NULL,
                note TEXT NOT NULL DEFAULT '',
                color TEXT NOT NULL DEFAULT 'blue',
                status TEXT NOT NULL DEFAULT 'existing',
                pos_x INTEGER NOT NULL DEFAULT 100,
                pos_y INTEGER NOT NULL DEFAULT 100,
                UNIQUE(diagram_id, schema_name, table_name)
            );

            CREATE TABLE IF NOT EXISTS erd_columns (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                table_id INTEGER NOT NULL REFERENCES erd_tables(id) ON DELETE CASCADE,
                ordinal INTEGER NOT NULL DEFAULT 0,
                name TEXT NOT NULL,
                data_type TEXT NOT NULL,
                is_pk INTEGER NOT NULL DEFAULT 0,
                is_nullable INTEGER NOT NULL DEFAULT 1,
                is_unique INTEGER NOT NULL DEFAULT 0,
                default_value TEXT NOT NULL DEFAULT '',
                note TEXT NOT NULL DEFAULT '',
                UNIQUE(table_id, name)
            );

            CREATE TABLE IF NOT EXISTS erd_relations (
                id INTEGER PRIMARY KEY AUTOINCREMENT,
                diagram_id INTEGER NOT NULL REFERENCES diagrams(id) ON DELETE CASCADE,
                name TEXT NOT NULL,
                from_table_id INTEGER NOT NULL REFERENCES erd_tables(id) ON DELETE CASCADE,
                from_column TEXT NOT NULL,
                to_table_id INTEGER NOT NULL REFERENCES erd_tables(id) ON DELETE CASCADE,
                to_column TEXT NOT NULL,
                cardinality TEXT NOT NULL DEFAULT '1:N',
                UNIQUE(diagram_id, name)
            );

            CREATE TABLE IF NOT EXISTS schema_meta (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            );
            """
        )

        # Non-destructive column migration for existing DBs
        cols = {r[1] for r in conn.execute("PRAGMA table_info(erd_tables)").fetchall()}
        if "color" not in cols:
            conn.execute("ALTER TABLE erd_tables ADD COLUMN color TEXT NOT NULL DEFAULT 'blue'")
            conn.execute(
                """UPDATE erd_tables
                   SET color = 'purple'
                   WHERE (schema_name = 'study' AND table_name = 'pendaftaran_tugas_akhir')
                      OR (schema_name = 'academic' AND table_name = 'master_jenis_tugas_akhir')"""
            )
            bump_meta(conn)
            conn.commit()

        if "status" not in cols:
            conn.execute("ALTER TABLE erd_tables ADD COLUMN status TEXT NOT NULL DEFAULT 'existing'")
            conn.execute(
                """UPDATE erd_tables
                   SET status = 'planned'
                   WHERE (schema_name = 'study' AND table_name = 'pendaftaran_tugas_akhir')
                      OR (schema_name = 'academic' AND table_name = 'master_jenis_tugas_akhir')"""
            )
            bump_meta(conn)
            conn.commit()

        # Non-destructive seed: hanya bila tabel diagrams masih kosong
        count = conn.execute("SELECT COUNT(*) FROM diagrams").fetchone()[0]
        if count == 0:
            ts = now_iso()
            cur = conn.execute(
                "INSERT INTO diagrams (slug, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                ("skripsi-uigm", "Desain Database Tugas Akhir UIGM", ts, ts),
            )
            diagram_id = cur.lastrowid

            # 1. people.mahasiswa (stub eksisting)
            cur_mhs = conn.execute(
                "INSERT INTO erd_tables (diagram_id, schema_name, table_name, note, pos_x, pos_y) VALUES (?, ?, ?, ?, ?, ?)",
                (diagram_id, "people", "mahasiswa", "Tabel eksisting (stub untuk relasi FK)", 80, 140),
            )
            mhs_id = cur_mhs.lastrowid
            mhs_cols = [
                (0, "id", "BIGINT", 1, 0, 1, "", "PK eksisting"),
                (1, "npm", "VARCHAR(30)", 0, 0, 1, "", "Nomor Pokok Mahasiswa"),
                (2, "name", "VARCHAR(150)", 0, 0, 0, "", "Nama lengkap mahasiswa"),
                (3, "prodi_id", "INTEGER", 0, 0, 0, "", "FK -> org.program_studi.code"),
            ]
            conn.executemany(
                """INSERT INTO erd_columns
                   (table_id, ordinal, name, data_type, is_pk, is_nullable, is_unique, default_value, note)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [(mhs_id, *c) for c in mhs_cols],
            )

            # 2. study.pendaftaran_tugas_akhir
            cur_ta = conn.execute(
                "INSERT INTO erd_tables (diagram_id, schema_name, table_name, note, pos_x, pos_y) VALUES (?, ?, ?, ?, ?, ?)",
                (
                    diagram_id,
                    "study",
                    "pendaftaran_tugas_akhir",
                    "Tahap 1: Data pendaftaran tugas akhir mahasiswa (1 mahasiswa bisa daftar berkali-kali)",
                    500,
                    60,
                ),
            )
            ta_id = cur_ta.lastrowid
            ta_cols = [
                (0, "id", "BIGINT", 1, 0, 1, "IDENTITY", "GENERATED ALWAYS AS IDENTITY"),
                (1, "uuid", "UUID", 0, 0, 1, "", "ID publik aman untuk API"),
                (2, "student_id", "BIGINT", 0, 0, 0, "", "FK -> people.mahasiswa.id (tanpa UNIQUE, 1:N)"),
                (3, "prodi_code", "INTEGER", 0, 0, 0, "", "FK -> org.program_studi.code"),
                (4, "tahun_akademik_id", "BIGINT", 0, 0, 0, "", "FK -> academic.tahun_akademik.id"),
                (5, "jenis_tugas_akhir", "VARCHAR(20)", 0, 0, 0, "", "CHECK: SKRIPSI | TESIS"),
                (6, "status", "VARCHAR(30)", 0, 0, 0, "'DRAFT'", "CHECK: DRAFT | MENUNGGU_VERIFIKASI | DITOLAK | DISETUJUI | SELESAI | DIBATALKAN"),
                (7, "krs_id", "BIGINT", 0, 1, 0, "NULL", "Opsional FK -> study.krs.id"),
                (8, "bukti_krs_path", "VARCHAR(500)", 0, 1, 0, "NULL", "Path objek MinIO"),
                (9, "bukti_krs_nama_asli", "VARCHAR(255)", 0, 1, 0, "NULL", "Nama berkas asli PDF KRS"),
                (10, "tagihan_spp_id", "BIGINT", 0, 1, 0, "NULL", "Opsional FK -> finance.tagihan_ukt.id"),
                (11, "bukti_keuangan_path", "VARCHAR(500)", 0, 1, 0, "NULL", "Path objek MinIO"),
                (12, "bukti_keuangan_nama_asli", "VARCHAR(255)", 0, 1, 0, "NULL", "Nama berkas asli bukti bebas SPP"),
                (13, "catatan_revisi", "TEXT", 0, 1, 0, "NULL", "Catatan penolakan/revisi dari kaprodi"),
                (14, "verified_by_user_id", "INTEGER", 0, 1, 0, "NULL", "FK -> auth.users.id"),
                (15, "submitted_at", "TIMESTAMPTZ", 0, 1, 0, "NULL", "Waktu kirim formulir"),
                (16, "verified_at", "TIMESTAMPTZ", 0, 1, 0, "NULL", "Waktu verifikasi kaprodi"),
                (17, "created_at", "TIMESTAMPTZ", 0, 0, 0, "NOW()", "Waktu dibuat"),
                (18, "updated_at", "TIMESTAMPTZ", 0, 0, 0, "NOW()", "Waktu diperbarui"),
            ]
            conn.executemany(
                """INSERT INTO erd_columns
                   (table_id, ordinal, name, data_type, is_pk, is_nullable, is_unique, default_value, note)
                   VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                [(ta_id, *c) for c in ta_cols],
            )

            # Relasi 1:N
            conn.execute(
                """INSERT INTO erd_relations
                   (diagram_id, name, from_table_id, from_column, to_table_id, to_column, cardinality)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    diagram_id,
                    "fk_pendaftaran_tugas_akhir_student_id_mahasiswa",
                    mhs_id,
                    "id",
                    ta_id,
                    "student_id",
                    "1:N",
                ),
            )

            conn.execute(
                "INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('version', '1'), ('updated_at', ?)",
                (ts,),
            )
            conn.commit()


def bump_meta(conn: sqlite3.Connection) -> tuple[int, str]:
    row = conn.execute("SELECT value FROM schema_meta WHERE key = 'version'").fetchone()
    ver = int(row["value"]) + 1 if row else 1
    ts = now_iso()
    conn.execute("INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('version', ?)", (str(ver),))
    conn.execute("INSERT OR REPLACE INTO schema_meta (key, value) VALUES ('updated_at', ?)", (ts,))
    conn.execute("UPDATE diagrams SET updated_at = ? WHERE slug = 'skripsi-uigm'", (ts,))
    return ver, ts


def read_meta() -> dict:
    with get_conn() as conn:
        rows = dict(conn.execute("SELECT key, value FROM schema_meta").fetchall())
        return {
            "version": int(rows.get("version", "0")),
            "updated_at": rows.get("updated_at", ""),
        }


def list_diagrams() -> list[dict]:
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT d.id, d.slug, d.title, d.updated_at,
                      (SELECT COUNT(*) FROM erd_tables t WHERE t.diagram_id = d.id) AS table_count
               FROM diagrams d
               ORDER BY d.id"""
        ).fetchall()
        return [dict(r) for r in rows]


def read_schema(slug: str = "skripsi-uigm") -> dict:
    with get_conn() as conn:
        diagram = conn.execute("SELECT * FROM diagrams WHERE slug = ?", (slug,)).fetchone()
        if not diagram:
            diagram = conn.execute("SELECT * FROM diagrams ORDER BY id LIMIT 1").fetchone()
        meta_rows = dict(conn.execute("SELECT key, value FROM schema_meta").fetchall())

        tables_out = []
        id_to_full = {}
        t_rows = conn.execute(
            "SELECT * FROM erd_tables WHERE diagram_id = ? ORDER BY id",
            (diagram["id"],),
        ).fetchall()
        for t in t_rows:
            full_id = f"{t['schema_name']}.{t['table_name']}"
            id_to_full[t["id"]] = full_id
            c_rows = conn.execute(
                "SELECT * FROM erd_columns WHERE table_id = ? ORDER BY ordinal, id",
                (t["id"],),
            ).fetchall()
            tables_out.append(
                {
                    "id": full_id,
                    "db_id": t["id"],
                    "schema": t["schema_name"],
                    "name": t["table_name"],
                    "note": t["note"],
                    "color": t["color"] if "color" in t.keys() and t["color"] else "blue",
                    "status": t["status"] if "status" in t.keys() and t["status"] else "existing",
                    "x": t["pos_x"],
                    "y": t["pos_y"],
                    "columns": [
                        {
                            "db_id": c["id"],
                            "name": c["name"],
                            "type": c["data_type"],
                            "pk": bool(c["is_pk"]),
                            "nullable": bool(c["is_nullable"]),
                            "unique": bool(c["is_unique"]),
                            "default": c["default_value"],
                            "note": c["note"],
                        }
                        for c in c_rows
                    ],
                }
            )

        r_rows = conn.execute(
            "SELECT * FROM erd_relations WHERE diagram_id = ? ORDER BY id",
            (diagram["id"],),
        ).fetchall()
        relations_out = [
            {
                "id": r["name"],
                "db_id": r["id"],
                "name": r["name"],
                "fromTable": id_to_full.get(r["from_table_id"], ""),
                "fromColumn": r["from_column"],
                "toTable": id_to_full.get(r["to_table_id"], ""),
                "toColumn": r["to_column"],
                "cardinality": r["cardinality"],
            }
            for r in r_rows
        ]

        return {
            "title": diagram["title"],
            "slug": diagram["slug"],
            "version": int(meta_rows.get("version", "1")),
            "updated_at": meta_rows.get("updated_at", diagram["updated_at"]),
            "tables": tables_out,
            "relations": relations_out,
        }


def replace_schema(payload: dict) -> dict:
    with DB_LOCK, get_conn() as conn:
        diagram = conn.execute("SELECT * FROM diagrams WHERE slug = 'skripsi-uigm'").fetchone()
        if not diagram:
            ts = now_iso()
            cur = conn.execute(
                "INSERT INTO diagrams (slug, title, created_at, updated_at) VALUES (?, ?, ?, ?)",
                ("skripsi-uigm", payload.get("title", "Desain Database Tugas Akhir UIGM"), ts, ts),
            )
            diagram_id = cur.lastrowid
        else:
            diagram_id = diagram["id"]
            if payload.get("title"):
                conn.execute("UPDATE diagrams SET title = ? WHERE id = ?", (payload["title"], diagram_id))

        conn.execute("DELETE FROM erd_relations WHERE diagram_id = ?", (diagram_id,))
        conn.execute("DELETE FROM erd_tables WHERE diagram_id = ?", (diagram_id,))

        full_to_id: dict[str, int] = {}
        for t in payload.get("tables", []):
            schema_name = t["schema"].strip()
            table_name = t["name"].strip()
            cur = conn.execute(
                "INSERT INTO erd_tables (diagram_id, schema_name, table_name, note, color, status, pos_x, pos_y) VALUES (?, ?, ?, ?, ?, ?, ?, ?)",
                (
                    diagram_id,
                    schema_name,
                    table_name,
                    t.get("note", ""),
                    t.get("color", "blue"),
                    t.get("status", "existing"),
                    int(t.get("x", 100)),
                    int(t.get("y", 100)),
                ),
            )
            tid = cur.lastrowid
            full_to_id[f"{schema_name}.{table_name}"] = tid
            for idx, c in enumerate(t.get("columns", [])):
                conn.execute(
                    """INSERT INTO erd_columns
                       (table_id, ordinal, name, data_type, is_pk, is_nullable, is_unique, default_value, note)
                       VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)""",
                    (
                        tid,
                        idx,
                        c["name"].strip(),
                        c["type"].strip(),
                        1 if c.get("pk") else 0,
                        1 if c.get("nullable", True) else 0,
                        1 if c.get("unique") else 0,
                        c.get("default", ""),
                        c.get("note", ""),
                    ),
                )

        for r in payload.get("relations", []):
            ft = full_to_id.get(r.get("fromTable", ""))
            tt = full_to_id.get(r.get("toTable", ""))
            if not ft or not tt:
                continue
            conn.execute(
                """INSERT INTO erd_relations
                   (diagram_id, name, from_table_id, from_column, to_table_id, to_column, cardinality)
                   VALUES (?, ?, ?, ?, ?, ?, ?)""",
                (
                    diagram_id,
                    r["name"].strip(),
                    ft,
                    r["fromColumn"].strip(),
                    tt,
                    r["toColumn"].strip(),
                    r.get("cardinality", "1:N"),
                ),
            )

        bump_meta(conn)
        conn.commit()
    return read_schema()


def safe_slug(slug: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9_-]+", "-", str(slug or "erd")).strip("-")
    return cleaned or "erd"


def _is_fk(relations: list[dict], table_id: str, col_name: str) -> bool:
    return any(r["toTable"] == table_id and r["toColumn"] == col_name for r in relations)


def _md_cell(val: object) -> str:
    return str("" if val is None else val).replace("|", "\\|").replace("\n", " ").strip()


def generate_markdown(data: dict) -> str:
    tables = data.get("tables", [])
    relations = data.get("relations", [])
    lines = [
        f"# {data.get('title', 'ERD Schema')}",
        "",
        f"- **Slug:** `{data.get('slug', '')}`",
        f"- **Versi:** {data.get('version', 0)}",
        f"- **Diperbarui:** {data.get('updated_at', '')}",
        f"- **Ringkasan:** {len(tables)} tabel, {len(relations)} relasi",
        "",
        "## Ringkasan Tabel",
        "",
        "| No. | Skema | Tabel | Status | Kolom | Keterangan |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    for i, t in enumerate(tables, 1):
        status = "Direncanakan" if t.get("status") == "planned" else "Sudah Ada"
        note = _md_cell(t.get("note", "")) or "-"
        lines.append(
            f"| {i} | `{t['schema']}` | `{t['name']}` | {status} | {len(t.get('columns', []))} | {note} |"
        )

    lines.extend(["", "## Kamus Data", ""])
    for t in tables:
        status = "Direncanakan" if t.get("status") == "planned" else "Sudah Ada"
        lines.append(f"### `{t['id']}` ({status})")
        if t.get("note"):
            lines.append("")
            lines.append(f"> {t['note']}")
        lines.extend(
            [
                "",
                "| Kolom | Tipe Data | Kunci | Nullable | Default | Catatan |",
                "| --- | --- | --- | --- | --- | --- |",
            ]
        )
        for c in t.get("columns", []):
            keys = []
            if c.get("pk"):
                keys.append("PK")
            if _is_fk(relations, t["id"], c["name"]):
                keys.append("FK")
            if not c.get("pk") and c.get("unique"):
                keys.append("UQ")
            key_str = ", ".join(keys) if keys else "-"
            nullable_str = "Ya" if c.get("nullable") else "Tidak"
            default_str = f"`{c['default']}`" if c.get("default") else "-"
            note_str = _md_cell(c.get("note", "")) or "-"
            lines.append(
                f"| `{c['name']}` | `{c['type']}` | {key_str} | {nullable_str} | {default_str} | {note_str} |"
            )
        lines.append("")

    lines.extend(["## Daftar Relasi", ""])
    if relations:
        lines.extend(
            [
                "| No. | Induk (1) | Anak (N) | Kardinalitas | Constraint |",
                "| --- | --- | --- | --- | --- |",
            ]
        )
        for i, r in enumerate(relations, 1):
            lines.append(
                f"| {i} | `{r['fromTable']}.{r['fromColumn']}` | `{r['toTable']}.{r['toColumn']}` | "
                f"{r.get('cardinality', '1:N')} | `{r['name']}` |"
            )
    else:
        lines.append("Tidak ada relasi.")
    lines.append("")
    return "\n".join(lines)


def generate_mermaid(data: dict) -> str:
    tables = data.get("tables", [])
    relations = data.get("relations", [])

    def ent_id(full_id: str) -> str:
        return re.sub(r"[^a-zA-Z0-9_]+", "_", full_id)

    lines = ["erDiagram"]
    for t in tables:
        lines.append(f"    {ent_id(t['id'])} {{")
        for c in t.get("columns", []):
            ctype = re.sub(r"\s+", "_", c["type"].replace("(", "_").replace(")", "").replace(",", "_")).strip("_")
            cname = re.sub(r"[^a-zA-Z0-9_]+", "_", c["name"])
            tags = []
            if c.get("pk"):
                tags.append("PK")
            if _is_fk(relations, t["id"], c["name"]):
                tags.append("FK")
            if not c.get("pk") and c.get("unique"):
                tags.append("UK")
            tag_str = f" {','.join(tags)}" if tags else ""
            note_clean = str(c.get("note", "")).replace('"', "'").replace("\n", " ").strip()
            comment_str = f' "{note_clean}"' if note_clean else ""
            lines.append(f"        {ctype} {cname}{tag_str}{comment_str}")
        lines.append("    }")

    if relations:
        lines.append("")
    card_map = {
        "1:N": "||--o{",
        "1:1": "||--||",
        "N:M": "}o--o{",
        "N:1": "}o--||",
    }
    for r in relations:
        op = card_map.get(r.get("cardinality", "1:N"), "||--o{")
        label = f"{r['fromColumn']}->{r['toColumn']}"
        lines.append(f"    {ent_id(r['fromTable'])} {op} {ent_id(r['toTable'])} : \"{label}\"")
    return "\n".join(lines) + "\n"


def generate_dbml(data: dict) -> str:
    tables = data.get("tables", [])
    relations = data.get("relations", [])

    def esc_dbml(text: str) -> str:
        return str(text or "").replace("\\", "\\\\").replace("'", "\\'").replace("\n", " ").strip()

    blocks = []
    for t in tables:
        lines = [f"Table {t['id']} {{"]
        for c in t.get("columns", []):
            attrs = []
            if c.get("pk"):
                attrs.append("pk")
            if c.get("default") == "IDENTITY":
                attrs.append("increment")
            if c.get("unique") and not c.get("pk"):
                attrs.append("unique")
            if not c.get("nullable") and not c.get("pk"):
                attrs.append("not null")
            if c.get("default") and c["default"] not in ("NULL", "IDENTITY"):
                dval = str(c["default"])
                if dval.startswith("'") and dval.endswith("'"):
                    attrs.append(f"default: {dval}")
                elif dval.upper() in ("TRUE", "FALSE") or re.match(r"^-?\d+(\.\d+)?$", dval):
                    attrs.append(f"default: {dval.lower()}")
                else:
                    attrs.append(f"default: `{dval}`")
            if c.get("note"):
                attrs.append(f"note: '{esc_dbml(c['note'])}'")
            attr_str = f" [{', '.join(attrs)}]" if attrs else ""
            lines.append(f"  {c['name']} {c['type']}{attr_str}")
        if t.get("note"):
            lines.append(f"  Note: '{esc_dbml(t['note'])}'")
        lines.append("}")
        blocks.append("\n".join(lines))

    ref_lines = []
    rel_map = {
        "1:N": "<",
        "1:1": "-",
        "N:M": "<>",
        "N:1": ">",
    }
    for r in relations:
        op = rel_map.get(r.get("cardinality", "1:N"), "<")
        ref_lines.append(f"Ref {r['name']}: {r['fromTable']}.{r['fromColumn']} {op} {r['toTable']}.{r['toColumn']}")

    out = "\n\n".join(blocks)
    if ref_lines:
        out += "\n\n" + "\n".join(ref_lines)
    return out + "\n"


def generate_postgres_sql(data: dict) -> str:
    blocks = []
    for t in data["tables"]:
        lines = []
        for c in t["columns"]:
            fks = [r for r in data["relations"] if r["toTable"] == t["id"] and r["toColumn"] == c["name"]]
            stmt = f"    {c['name']} {c['type']}"
            if c["pk"] and c["default"] == "IDENTITY":
                stmt += " GENERATED ALWAYS AS IDENTITY PRIMARY KEY"
            elif c["pk"]:
                stmt += " PRIMARY KEY"
            else:
                if c["unique"]:
                    stmt += " UNIQUE"
                if not c["nullable"]:
                    stmt += " NOT NULL"
                if c["default"] and c["default"] not in ("NULL", "IDENTITY"):
                    stmt += f" DEFAULT {c['default']}"
            if fks:
                stmt += f" REFERENCES {fks[0]['fromTable']}({fks[0]['fromColumn']})"
            lines.append(stmt)
        header = f"-- {t['note']}" if t.get("note") else f"-- {t['id']}"
        blocks.append(f"{header}\nCREATE TABLE {t['id']} (\n" + ",\n".join(lines) + "\n);")
    return "\n\n".join(blocks) + "\n"


class ERDHandler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(APP_DIR / "static"), **kwargs)

    def _send_bytes(self, code: int, body: bytes, content_type: str, filename: str | None = None) -> None:
        self.send_response(code)
        self.send_header("Content-Type", content_type)
        if filename:
            self.send_header("Content-Disposition", f'attachment; filename="{filename}"')
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, code: int, data: dict, filename: str | None = None) -> None:
        self._send_bytes(
            code,
            json.dumps(data, ensure_ascii=False, indent=2 if filename else None).encode("utf-8"),
            "application/json; charset=utf-8",
            filename=filename,
        )

    def _read_json(self) -> dict:
        length = int(self.headers.get("Content-Length", "0"))
        return json.loads(self.rfile.read(length).decode("utf-8"))

    def do_GET(self) -> None:
        parsed = urlparse(self.path)
        path = parsed.path
        qs = parse_qs(parsed.query)
        slug = qs.get("slug", ["skripsi-uigm"])[0]
        download = qs.get("download", ["0"])[0] in ("1", "true", "yes")
        fname_base = safe_slug(slug)
        if path == "/api/health":
            self._send_json(200, {"status": "ok", "db": str(DB_PATH)})
            return
        if path == "/api/meta":
            self._send_json(200, read_meta())
            return
        if path == "/api/diagrams":
            self._send_json(200, {"diagrams": list_diagrams()})
            return
        if path == "/api/schema":
            self._send_json(200, read_schema(slug))
            return
        if path == "/api/export/sql":
            sql = generate_postgres_sql(read_schema(slug))
            self._send_bytes(
                200,
                sql.encode("utf-8"),
                "text/plain; charset=utf-8",
                filename=f"{fname_base}.sql" if download else None,
            )
            return
        if path == "/api/export/json":
            self._send_json(200, read_schema(slug), filename=f"{fname_base}.json" if download else None)
            return
        if path == "/api/export/markdown":
            md = generate_markdown(read_schema(slug))
            self._send_bytes(
                200,
                md.encode("utf-8"),
                "text/markdown; charset=utf-8",
                filename=f"{fname_base}.md" if download else None,
            )
            return
        if path == "/api/export/mermaid":
            mmd = generate_mermaid(read_schema(slug))
            self._send_bytes(
                200,
                mmd.encode("utf-8"),
                "text/plain; charset=utf-8",
                filename=f"{fname_base}.mmd" if download else None,
            )
            return
        if path == "/api/export/dbml":
            dbml = generate_dbml(read_schema(slug))
            self._send_bytes(
                200,
                dbml.encode("utf-8"),
                "text/plain; charset=utf-8",
                filename=f"{fname_base}.dbml" if download else None,
            )
            return
        super().do_GET()

    def do_PUT(self) -> None:
        path = urlparse(self.path).path
        if path == "/api/schema":
            try:
                payload = self._read_json()
                if not isinstance(payload, dict) or "tables" not in payload or "relations" not in payload:
                    self._send_json(400, {"error": "Payload wajib memiliki tables dan relations"})
                    return
                self._send_json(200, replace_schema(payload))
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
            return
        self._send_json(404, {"error": "Not found"})

    def end_headers(self) -> None:
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def do_PATCH(self) -> None:
        path = urlparse(self.path).path
        if path.startswith("/api/tables/") and path.endswith("/color"):
            parts = path.split("/")
            try:
                table_db_id = int(parts[3])
                body = self._read_json()
                allowed = {"blue", "purple", "emerald", "amber", "rose", "cyan"}
                color = str(body.get("color", "blue")).lower()
                if color not in allowed:
                    self._send_json(400, {"error": f"Warna tidak valid: {color}"})
                    return
                with DB_LOCK, get_conn() as conn:
                    conn.execute("UPDATE erd_tables SET color = ? WHERE id = ?", (color, table_db_id))
                    ver, ts = bump_meta(conn)
                    conn.commit()
                self._send_json(200, {"version": ver, "updated_at": ts, "color": color})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
            return
        if path.startswith("/api/tables/") and path.endswith("/position"):
            parts = path.split("/")
            try:
                table_db_id = int(parts[3])
                body = self._read_json()
                with DB_LOCK, get_conn() as conn:
                    conn.execute(
                        "UPDATE erd_tables SET pos_x = ?, pos_y = ? WHERE id = ?",
                        (int(body["x"]), int(body["y"]), table_db_id),
                    )
                    ver, ts = bump_meta(conn)
                    conn.commit()
                self._send_json(200, {"version": ver, "updated_at": ts})
            except Exception as exc:
                self._send_json(400, {"error": str(exc)})
            return
        self._send_json(404, {"error": "Not found"})

    def log_message(self, format: str, *args) -> None:
        return


if __name__ == "__main__":
    init_db()
    print(f"ERD Studio listening on http://{HOST}:{PORT} | SQLite DB: {DB_PATH}", flush=True)
    server = ThreadingHTTPServer((HOST, PORT), ERDHandler)
    server.serve_forever()
