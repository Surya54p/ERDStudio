---
name: erd-studio
description: >-
  Panduan lengkap menggunakan dan mengelola aplikasi ERD Studio lokal terpusat
  (Docker erd-studio di http://127.0.0.1:8081 dengan database SQLite persisten).
  Gunakan skill ini saat merancang, menambah, mengubah, menghapus, mengekspor,
  atau memverifikasi tabel, kolom, relasi, warna, status, maupun catatan (note) ERD.
---

# ERD Studio Lokal — AI Agent Skill

Skill ini menjelaskan cara AI Agent berinteraksi dengan aplikasi **ERD Studio** lokal (`http://127.0.0.1:8081`), termasuk properti skema, endpoint REST API, format ekspor, dan aturan wajib saat memodifikasi diagram.

## 1. Informasi Infrastruktur

- **URL Aplikasi & API**: `http://127.0.0.1:8081`
- **Database Persisten**: SQLite (WAL + `PRAGMA foreign_keys = ON`) di `/data/erd.db`
- **Docker Volume**: `erd_studio_data` (aman saat rebuild/restart kontainer)
- **Sinkronisasi Real-Time**: Browser melakukan polling `GET /api/meta` setiap 1,5 detik dan otomatis memuat ulang kanvas setiap kali `version` bertambah.
- **Batas Tanggung Jawab**: ERD Studio hanya menyimpan *rancangan* diagram, bukan migrasi langsung ke database proyek.

## 2. Daftar Endpoint REST API

| Method | Endpoint | Fungsi |
| :--- | :--- | :--- |
| `GET` | `/api/health` | Status hidup server dan lokasi file SQLite |
| `GET` | `/api/meta` | `{ version, updated_at }` untuk polling sinkronisasi |
| `GET` | `/api/diagrams` | Daftar seluruh diagram/skema beserta `table_count` |
| `GET` | `/api/schema?slug=<slug>` | Ambil struktur lengkap tabel, kolom, dan relasi |
| `PUT` | `/api/schema` | Simpan perubahan skema secara atomik (menaikkan `version`) |
| `PATCH` | `/api/tables/{db_id}/position` | Perbarui koordinat `x`, `y` satu tabel |
| `PATCH` | `/api/tables/{db_id}/color` | Perbarui warna satu tabel (`blue`, `purple`, `emerald`, `amber`, `rose`, `cyan`) |
| `GET` | `/api/export/sql?slug=<slug>&download=1` | Ekspor PostgreSQL DDL (`.sql`) |
| `GET` | `/api/export/dbml?slug=<slug>&download=1` | Ekspor DBML (`.dbml`) |
| `GET` | `/api/export/json?slug=<slug>&download=1` | Ekspor cadangan JSON (`.json`) |
| `GET` | `/api/export/markdown?slug=<slug>&download=1` | Ekspor Kamus Data Markdown (`.md`) |
| `GET` | `/api/export/mermaid?slug=<slug>&download=1` | Ekspor Mermaid `erDiagram` (`.mmd`) |

*(Ekspor gambar vektor `.svg` dan raster `.png` 2× dijalankan di sisi browser lewat menu **Ekspor**.)*

## 3. Aturan Wajib Saat Mengelola ERD

1. **Selalu baca kondisi terbaru sebelum menulis (`GET` → ubah → `PUT`)** agar posisi `x`/`y`, warna, dan perubahan pengguna di browser tidak tertimpa.
2. **Jangan mengubah atau menghapus tabel/kolom di luar permintaan.** Saat mengganti nama tabel, wajib ikut memperbarui `fromTable` dan `toTable` pada seluruh relasi terkait.
3. **Konsistensi status & warna bawaan:**
   - Tabel eksisting di proyek: `status: "existing"`, `color: "blue"`.
   - Tabel baru yang sedang dirancang: `status: "planned"`, `color: "purple"`.
4. **Penamaan akurat:** gunakan `snake_case` penuh tanpa singkatan ambigu, dan pastikan tipe data FK sama persis dengan PK/kolom target di proyek aktual.
5. **Setiap kolom baru wajib memiliki `note` informatif** (fungsi, `CHECK` constraint, target FK, atau aturan partial unique index).
6. **Tidak menambah kolom spekulatif** tanpa kebutuhan yang jelas.
7. **Tata letak rapi tanpa tumpang tindih** (lebar standar kartu tabel: `316 px`).
8. **Non-destruktif:** jangan menjalankan operasi destruktif pada `/data/erd.db`. Saat mengubah `server.py` atau `static/index.html`, rebuild dengan `docker compose up -d --build`.

## 4. Pola Cepat Memodifikasi Skema via Python

```python
import json, urllib.request

base = "http://127.0.0.1:8081"
slug = "skripsi-uigm"

data = json.loads(urllib.request.urlopen(f"{base}/api/schema?slug={slug}").read().decode())

# Modifikasi minimal pada data["tables"] / data["relations"] di sini...

req = urllib.request.Request(
    f"{base}/api/schema",
    data=json.dumps(data).encode("utf-8"),
    headers={"Content-Type": "application/json"},
    method="PUT",
)
saved = json.loads(urllib.request.urlopen(req).read().decode())
print("Updated version:", saved["version"])
```
