# LEARNING.md — step-by-step notes

One section per step of `PLAN.md`: what was built, why, and how to explain it.

---

## Step 1 — Repo skeleton, Docker PostgreSQL, connection check

### English

**What we built**

- The folder structure of the project and a `.gitignore`.
- `docker-compose.yml`: PostgreSQL 16 running in a Docker container.
- `.env.example`: the five connection settings (`PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`).
- `requirements.txt`: the Python packages, with pinned versions.
- `config/settings.yaml`: seed, date range, sizes, break rates, tolerance.
- `sql/00_schemas.sql`: one schema per pipeline layer.
- `pipeline/db.py` and `pipeline/run.py`: a connection helper and the `check` command.

How to run it (PowerShell):

```powershell
Copy-Item .env.example .env
docker compose up -d
python -m venv .venv
.venv\Scripts\Activate.ps1
pip install -r requirements.txt
python -m pipeline.run check
```

**Why this design**

- **PostgreSQL in Docker.** Nothing is installed on Windows itself. Everybody (you, a reviewer, GitHub Actions) gets exactly the same database version with one command. The data lives in a *named volume*, so `docker compose down` keeps it and `docker compose down -v` gives a clean start.
- **Healthcheck.** A container can be "running" while PostgreSQL inside is still starting. `pg_isready` reports "healthy" only when the database accepts connections.
- **`.env` + `.env.example`.** Settings that differ per machine (and passwords) do not belong in code. `.env` is gitignored; `.env.example` is committed as a template. Docker Compose and Python both read the same `.env`, so the settings exist in one place.
- **One schema per layer** (`src → staging → dwh → dq / recon → mart`). The schema name tells you how far the data has been processed and who may use it: analysts read `mart`, nobody reports from `src`.
- **Idempotent SQL.** `CREATE SCHEMA IF NOT EXISTS` can run 100 times with the same result. Every pipeline step will follow this rule, so "just run it again" is always safe.
- **Pinned versions** (`pandas==2.3.3`). The project behaves the same next year as today.

**Key code**

```python
# pipeline/db.py
load_dotenv(PROJECT_ROOT / ".env")      # .env -> environment variables

def get_connection():
    return psycopg.connect(
        host=os.getenv("PGHOST", "localhost"),   # default if the variable is not set
        ...
    )
```

`load_dotenv` does not overwrite variables that already exist. In GitHub Actions we will set `PGHOST` etc. directly, and the same code works without a `.env` file.

```python
# pipeline/db.py
def run_sql_file(conn, filename):
    sql_text = (SQL_DIR / filename).read_text(encoding="utf-8")
    try:
        conn.execute(sql_text)
        conn.commit()        # make the changes permanent
    except Exception:
        conn.rollback()      # undo everything from this file
        raise
```

A whole SQL file is one *transaction*: either every statement succeeds, or none of them is applied. The pipeline can never stop "half way through a file".

```python
# pipeline/run.py
rows = conn.execute(
    "SELECT schema_name FROM information_schema.schemata WHERE schema_name = ANY(%s)",
    (EXPECTED_SCHEMAS,),
).fetchall()
```

`check` does not trust that the SQL ran; it asks the database catalog (`information_schema`) whether the schemas really exist. `%s` is a *query parameter*: values are sent separately from the SQL text, which prevents SQL injection.

**Alternatives rejected**

| Alternative | Why not |
|---|---|
| Install PostgreSQL directly on Windows | Different versions per machine, hard to reset, not reproducible in CI. |
| SQLite or DuckDB as the warehouse | Simpler, but banks use server databases; schemas, `COPY` and `COMMENT ON` are PostgreSQL skills worth showing. (DuckDB is still used in the browser app.) |
| dbt for transformations | Great tool, but it hides the SQL execution order. Plain numbered SQL files are easier to explain line by line. |
| SQLAlchemy / an ORM | An extra abstraction layer. We write SQL anyway, so `psycopg` alone is enough. |
| Settings hard-coded in Python | Changing a rate would mean editing code. A YAML file separates configuration from logic. |

### Türkçe

**Ne yaptık**

- Projenin klasör yapısını ve `.gitignore` dosyasını oluşturduk.
- `docker-compose.yml`: Docker container içinde çalışan PostgreSQL 16.
- `.env.example`: beş bağlantı ayarı (`PGHOST`, `PGPORT`, `PGDATABASE`, `PGUSER`, `PGPASSWORD`).
- `requirements.txt`: versiyonları sabitlenmiş (pinned) Python paketleri.
- `config/settings.yaml`: seed, tarih aralığı, tablo boyutları, break oranları, tolerance.
- `sql/00_schemas.sql`: her pipeline katmanı (layer) için bir schema.
- `pipeline/db.py` ve `pipeline/run.py`: bağlantı yardımcı fonksiyonu ve `check` komutu.

**Neden bu tasarım**

- **Docker içinde PostgreSQL.** Windows'a hiçbir şey kurmuyoruz. Sen, projeyi inceleyen kişi ve GitHub Actions tek komutla aynı veritabanı versiyonunu alıyor. Veri bir *named volume* içinde durur: `docker compose down` veriyi korur, `docker compose down -v` sıfırdan başlatır.
- **Healthcheck.** Container "running" görünürken içindeki PostgreSQL hâlâ açılıyor olabilir. `pg_isready`, veritabanı gerçekten bağlantı kabul ettiğinde "healthy" der.
- **`.env` + `.env.example`.** Makineye göre değişen ayarlar ve şifreler kodun içinde durmaz. `.env` git'e girmez (gitignore); `.env.example` şablon olarak commit edilir. Docker Compose ve Python aynı `.env` dosyasını okur, yani ayarlar tek bir yerde durur.
- **Her layer için bir schema** (`src → staging → dwh → dq / recon → mart`). Schema adı, verinin ne kadar işlendiğini ve kimin kullanabileceğini söyler: analistler `mart` okur, kimse `src` üzerinden rapor üretmez.
- **Idempotent SQL.** `CREATE SCHEMA IF NOT EXISTS` 100 kere çalışsa da sonuç aynıdır. Pipeline'ın her adımı bu kurala uyacak; böylece "tekrar çalıştır" her zaman güvenlidir.
- **Pinned versions.** Proje bir yıl sonra da bugünkü gibi çalışır.

**Önemli kod parçaları**

- `load_dotenv(...)`: `.env` dosyasındaki `KEY=VALUE` satırlarını environment variable olarak yükler. Zaten tanımlı olan değişkenleri ezmez; bu yüzden GitHub Actions'ta `.env` dosyası olmadan da aynı kod çalışır.
- `os.getenv("PGHOST", "localhost")`: değişken yoksa default değeri kullanır.
- `run_sql_file`: bir SQL dosyasının tamamı tek bir *transaction* olarak çalışır. Hata olursa `rollback` ile o dosyadaki her şey geri alınır, başarılıysa `commit` ile kalıcı olur. Pipeline asla "dosyanın yarısında" kalmaz.
- `check`: SQL'in çalıştığına güvenmek yerine `information_schema` kataloğuna sorarak schema'ların gerçekten var olduğunu doğrular. `%s` bir *query parameter*'dır: değerler SQL metninden ayrı gönderilir, bu da SQL injection'ı önler.

**Reddedilen alternatifler**

- PostgreSQL'i doğrudan Windows'a kurmak: her makinede farklı versiyon, sıfırlaması zor, CI'da tekrarlanamaz.
- Warehouse olarak SQLite / DuckDB: daha basit ama bankalar server veritabanı kullanır; schema, `COPY`, `COMMENT ON` gösterilmeye değer PostgreSQL becerileri.
- dbt: iyi bir araç ama SQL'in çalışma sırasını gizler. Numaralı düz SQL dosyalarını satır satır anlatmak daha kolay.
- SQLAlchemy / ORM: gereksiz bir soyutlama katmanı; zaten SQL yazıyoruz.
- Ayarları Python içine gömmek: bir oranı değiştirmek için kod düzenlemek gerekirdi. YAML dosyası konfigürasyonu mantıktan ayırır.

### Glossary (EN → TR)

| Term | Türkçe |
|---|---|
| container | Uygulamayı ve bağımlılıklarını izole çalıştıran paket (konteyner) |
| image | Container'ın oluşturulduğu şablon (`postgres:16`) |
| named volume | Container silinse de verinin kaldığı Docker depolama alanı |
| healthcheck | Servisin gerçekten hazır olup olmadığını ölçen kontrol |
| environment variable | Ortam değişkeni; programa dışarıdan verilen ayar |
| schema | Veritabanı içinde tabloları gruplayan isim alanı |
| layer | Pipeline katmanı (src, staging, dwh, mart) |
| idempotent | Kaç kere çalıştırılırsa çalıştırılsın aynı sonucu veren |
| transaction | Ya hep ya hiç çalışan işlem grubu |
| commit / rollback | Değişiklikleri kalıcı yapmak / geri almak |
| query parameter | SQL metninden ayrı gönderilen değer (`%s`) |
| pinned version | Sabitlenmiş paket versiyonu |
| driver | Programın veritabanıyla konuşmasını sağlayan kütüphane (`psycopg`) |

### Interview questions

- Q: Why did you run PostgreSQL in Docker instead of installing it?
  A: Reproducibility. One command gives the same PostgreSQL 16 on my laptop, on a reviewer's machine and in CI, and I can reset the database by deleting the volume.

- Q: What is the difference between `docker compose down` and `docker compose down -v`?
  A: `down` removes the container but keeps the named volume, so the data survives. `-v` also deletes the volume, so the next start is an empty database.

- Q: Why do you have separate schemas for src, staging, dwh and mart?
  A: Each schema is one layer with one responsibility: raw data, cleaned data, the modelled star schema, report-ready aggregates. It makes lineage clear and lets you grant access per layer, for example analysts only on `mart`.

- Q: What does idempotent mean and why does it matter in a pipeline?
  A: Running the same step again gives the same end state. Pipelines fail and get re-run; an idempotent step can be re-run without duplicates or errors.

- Q: Where do you keep the database password?
  A: In a `.env` file that is gitignored. The repository only contains `.env.example` with local development defaults. In CI the values come from the workflow environment.

- Q: What happens if a statement in the middle of a SQL file fails?
  A: The file runs in one transaction, so I roll back and nothing from that file is applied. The database is never left half-updated.

- Q: Why `%s` parameters instead of building the SQL string with f-strings?
  A: Parameters are sent separately from the SQL text, so a value can never be executed as SQL. That prevents SQL injection and handles quoting and types correctly.
