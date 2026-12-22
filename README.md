# ERD Studio

**Canvas ERD lokal yang dirancang khusus untuk berkolaborasi mendesain basis data bersama AI Agent.**

Diskusikan tabel, kolom, tipe data, *constraint*, dan relasi dengan AI Agent (Antigravity, Claude Code, Cursor, Codex, atau lainnya) — setiap perubahan yang dikirim agen lewat REST API langsung tampil di browser secara *real-time* tanpa perlu *refresh* manual.

![Preview ERD Studio](docs/preview.jpg)

---

## Mengapa Dibuat untuk AI Agent?

Alat ERD tradisional dirancang untuk klik-dan-tarik manual yang lambat saat beriterasi bersama AI. **ERD Studio** membalik pendekatan tersebut:

- **API-First & Real-Time Polling** — AI Agent memodifikasi skema melalui `GET /api/schema` → `PUT /api/schema`; browser memeriksa `GET /api/meta` setiap 1,5 detik dan otomatis merender ulang kanvas.
- **Tanpa Dependensi Berat** — Backend murni Python 3.12 (`ThreadingHTTPServer` + SQLite WAL), frontend murni HTML/CSS/JS tanpa *build step* dan tanpa CDN eksternal.
- **Aman untuk Database Proyek** — Hanya menyimpan *rancangan* diagram di SQLite terisolasi (`/data/erd.db`), tidak pernah menyentuh atau mengubah PostgreSQL/database produksi secara langsung.
- **Konteks Lengkap untuk Manusia & AI** — Setiap tabel memiliki status **Sudah Ada** (`existing`) atau **Direncanakan** (`planned`), warna khusus, serta catatan (*note*) per tabel dan per kolom.

---

## Fitur Utama

- **Kanvas Interaktif** — *pan*, *zoom* (scroll), *fit view* (klik ganda kanvas), dan geser posisi kartu tabel (koordinat otomatis tersimpan).
- **Sorot Relasi Cerdas** — Saat kursor diarahkan (*hover*) ke kolom berelasi, tabel dan garis yang **tidak terhubung otomatis meredup**, sementara kolom asal/tujuan ikut disorot.
- **Klik untuk Menyalin** — Klik baris kolom untuk menyalin nama, tipe, kunci (`PK`/`FK`/`UQ`), `NULL`/`NOT NULL`, `DEFAULT`, dan catatannya. Klik nama tabel untuk menyalin ringkasan seluruh kolomnya.
- **Tema Warna per Tabel** — Pilih warna header (`blue`, `purple`, `emerald`, `amber`, `rose`, `cyan`) langsung dari tombol warna pada kartu tabel.
- **7 Format Ekspor** — Melalui menu **Ekspor** di bilah navigasi kiri atas:
  - **Skema & Kode:** PostgreSQL DDL (`.sql`), DBML (`.dbml`), JSON Backup (`.json`)
  - **Dokumentasi:** Kamus Data Markdown (`.md`), Mermaid `erDiagram` (`.mmd`)
  - **Gambar Kanvas:** SVG Vektor (`.svg`), PNG HD 2× (`.png`)

---

## Menjalankan Secara Lokal (Docker)

```bash
git clone git@github.com:Surya54p/ERDStudio.git
cd ERDStudio
docker compose up -d --build
```

Buka **http://127.0.0.1:8081** di browser. Data skema tersimpan persisten pada Docker volume `erd_studio_data` (`/data/erd.db`).

---

## Daftar Endpoint REST API

| Method | Endpoint | Fungsi |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Status server dan lokasi file SQLite |
| `GET` | `/api/meta` | `{ version, updated_at }` untuk sinkronisasi otomatis |
| `GET` | `/api/diagrams` | Daftar seluruh diagram beserta `table_count` |
| `GET` | `/api/schema?slug=<slug>` | Ambil struktur lengkap tabel, kolom, dan relasi |
| `PUT` | `/api/schema` | Simpan perubahan skema secara atomik (menaikkan `version`) |
| `PATCH` | `/api/tables/{db_id}/position` | Simpan koordinat `x`, `y` satu tabel |
| `PATCH` | `/api/tables/{db_id}/color` | Ubah warna header satu tabel |
| `GET` | `/api/export/sql?slug=<slug>&download=1` | Ekspor PostgreSQL DDL (`.sql`) |
| `GET` | `/api/export/dbml?slug=<slug>&download=1` | Ekspor DBML untuk dbdiagram.io (`.dbml`) |
| `GET` | `/api/export/json?slug=<slug>&download=1` | Ekspor cadangan JSON (`.json`) |
| `GET` | `/api/export/markdown?slug=<slug>&download=1` | Ekspor Kamus Data Markdown (`.md`) |
| `GET` | `/api/export/mermaid?slug=<slug>&download=1` | Ekspor diagram Mermaid `erDiagram` (`.mmd`) |

*(Ekspor `.svg` dan `.png` 2× dijalankan langsung di sisi browser melalui menu **Ekspor**.)*

---

## Pola Cepat untuk AI Agent (Python)

```python
import json, urllib.request

base = "http://127.0.0.1:8081"
slug = "skripsi-uigm"

# 1. Selalu baca kondisi terbaru sebelum mengubah
data = json.loads(urllib.request.urlopen(f"{base}/api/schema?slug={slug}").read().decode())

# 2. Lakukan perubahan minimal pada data["tables"] / data["relations"] di sini...

# 3. Simpan kembali secara atomik
req = urllib.request.Request(
    f"{base}/api/schema",
    data=json.dumps(data).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="PUT",
)
saved = json.loads(urllib.request.urlopen(req).read().decode())
print("Updated version:", saved["version"])
```

---

## Skill untuk AI Agent (`SKILL.md`)

Repositori ini menyertakan berkas skill siap pakai di [`skills/erd-studio/SKILL.md`](skills/erd-studio/SKILL.md). Kamu dapat menyalin folder `skills/erd-studio` ke direktori *skills* AI Agent milikmu (misalnya `~/.gemini/config/skills/erd-studio/`) atau menempelkan isi ringkas di bawah ini ke *system prompt* / `AGENTS.md`:

```markdown
---
name: erd-studio
description: >-
  Panduan menggunakan aplikasi ERD Studio lokal (http://127.0.0.1:8081)
  untuk merancang, menambah, mengubah, menghapus, dan mengekspor tabel,
  kolom, relasi, warna, status, serta catatan ERD secara langsung bersama AI Agent.
---

# Aturan Wajib AI Agent saat Mengelola ERD Studio

1. Selalu baca kondisi terbaru (`GET /api/schema?slug=<slug>`) sebelum menulis (`PUT /api/schema`).
2. Jangan mengubah atau menghapus tabel/kolom di luar permintaan pengguna.
   Saat mengganti nama tabel, perbarui juga `fromTable` dan `toTable` pada seluruh relasi terkait.
3. Konsistensi status & warna bawaan:
   - Tabel eksisting di proyek: `status: "existing"`, `color: "blue"`.
   - Tabel baru yang sedang dirancang: `status: "planned"`, `color: "purple"`.
4. Gunakan penamaan `snake_case` lengkap tanpa singkatan ambigu, dan pastikan
   tipe data FK sama persis dengan PK/kolom target di proyek aktual.
5. Setiap kolom baru wajib memiliki `note` informatif (fungsi, `CHECK` constraint,
   target FK, atau aturan partial unique index).
6. Jangan menambah kolom spekulatif tanpa kebutuhan yang jelas.
7. Letakkan tabel baru di area kosong dekat tabel induknya agar tidak tumpang tindih
   (lebar standar kartu: `316 px`).
8. Jangan melakukan perubahan destruktif pada `/data/erd.db`.
   Saat mengubah kode `server.py` atau `static/index.html`, rebuild dengan:
   `docker compose up -d --build`.
```

---

## Struktur Proyek

```text
.
├── Dockerfile
├── docker-compose.yml
├── server.py               # Backend API Python 3.12 + SQLite WAL + generator ekspor
├── static/
│   └── index.html          # Antarmuka kanvas ERD interaktif + renderer SVG/PNG
├── docs/
│   └── preview.jpg         # Tangkapan layar aplikasi
└── skills/
    └── erd-studio/
        └── SKILL.md        # Skill siap pakai untuk AI Agent
```
