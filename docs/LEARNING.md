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

---

## Step 2 — Real FX rates from NBP

### English

**What we built**

- `generator/fetch_nbp.py`: downloads real EUR and CHF mid rates (NBP Table A) and writes `data/reference/fx_rates.csv`.
- `tests/test_fx_rates.py`: five checks on the CSV (columns, every business day present, no duplicates, plausible values, valid `source`).
- The CSV itself is committed: 504 business days × 2 currencies = 1,008 rows.

Run it with `python -m generator.fetch_nbp`, test with `python -m pytest`.

**Why this design**

- **Real rates, not random ones.** FX rates are the only real data in the project. The `FX_RATE_DATE` break ("GL used the rate of the wrong day") is only convincing if neighbouring days have realistic, slightly different rates.
- **Cached and committed.** The pipeline must give identical results on every run and must work without internet (for example in CI). So the API is called only by this one script, and everything else reads the CSV. If the API is down, the script keeps the old file.
- **93-day windows.** The NBP API rejects longer ranges with HTTP 400, so the script loops: window 1, window 2, ... until the end date.
- **Business day = Monday–Friday and not a Polish public holiday.** NBP publishes nothing on holidays (for example 6 January). The holiday list is written out in the script. We verified it: the business days from our list match NBP's real publication days exactly (497 of 497).
- **`source` column.** The project period ends on 2026-12-31, but the script was first run on 2026-12-18. NBP cannot publish future rates, so the last 7 business days repeat the last known rate and are marked `CARRIED_FORWARD`. Honest labelling is better than pretending: anyone can see which rates are real. Re-running the script after year-end replaces them.
- **Month-ends on weekends.** A month-end like Saturday 2025-05-31 has no rate. Later steps will use the *last rate on or before* the month-end, which is standard practice in banks.

**Key code**

```python
window_end = min(window_start + timedelta(days=MAX_DAYS_PER_REQUEST - 1), end)
...
window_start = window_end + timedelta(days=1)
```

Pagination by date: each request covers at most 93 days, and the next window starts the day after the previous one ended, so no day is fetched twice or skipped.

```python
merged = all_days.merge(one, on="rate_date", how="left")
merged["source"] = merged["mid_rate"].notna().map({True: "NBP", False: "CARRIED_FORWARD"})
merged["mid_rate"] = merged["mid_rate"].ffill()
```

A *left join* from the calendar of business days keeps every day, even when NBP has no rate. Rows without a rate are labelled first, and then `ffill` (forward fill) copies the last known rate down.

```python
except requests.RequestException as error:
    if OUTPUT_PATH.exists():
        return          # keep the cached file
    sys.exit(1)         # no cache -> fail loudly
```

Graceful fallback, but only when there is something to fall back to.

**Alternatives rejected**

| Alternative | Why not |
|---|---|
| Random-walk synthetic rates | Not credible; a reviewer can check real rates against nbp.pl. |
| Call the API on every pipeline run | Slow, breaks offline and in CI, and results could change between runs. |
| A holiday library (`holidays`) | One more dependency for 28 dates; an explicit list is easier to explain and was verified against NBP. |
| Store a rate for every calendar day | Hides the weekend logic. "Last rate on or before" is the real banking rule and worth showing in SQL. |
| Shorten the period to end in November | Changes the plan's 24 month-ends; labelling the estimated rows is more transparent. |

### Türkçe

**Ne yaptık**

- `generator/fetch_nbp.py`: NBP Table A'dan gerçek EUR ve CHF mid rate'lerini indirir ve `data/reference/fx_rates.csv` dosyasına yazar.
- `tests/test_fx_rates.py`: CSV üzerinde beş kontrol (kolonlar, her business day mevcut mu, duplicate yok, makul değerler, geçerli `source`).
- CSV commit edildi: 504 business day × 2 currency = 1.008 satır.

**Neden bu tasarım**

- **Rastgele değil, gerçek kurlar.** Projedeki tek gerçek veri FX rate'ler. `FX_RATE_DATE` break'i ("GL yanlış günün kurunu kullandı") ancak komşu günlerin kurları gerçekçi ve biraz farklıysa inandırıcı olur.
- **Cache edilmiş ve commit edilmiş.** Pipeline her çalıştığında aynı sonucu vermeli ve internet olmadan da çalışmalı (örneğin CI'da). Bu yüzden API'yi sadece bu script çağırır, geri kalan her şey CSV'yi okur. API çalışmıyorsa script eski dosyayı korur.
- **93 günlük pencereler.** NBP API daha uzun aralıkları HTTP 400 ile reddeder; script pencere pencere ilerler.
- **Business day = Pazartesi–Cuma ve Polonya resmi tatili değil.** NBP tatil günlerinde kur yayınlamaz (örneğin 6 Ocak). Tatil listesi script içinde açıkça yazılı. Doğruladık: bizim business day listemiz NBP'nin gerçek yayın günleriyle birebir aynı (497 / 497).
- **`source` kolonu.** Proje dönemi 2026-12-31'de bitiyor ama script ilk kez 2026-12-18'de çalıştı. NBP gelecekteki kurları yayınlayamaz; bu yüzden son 7 business day son bilinen kuru tekrar eder ve `CARRIED_FORWARD` olarak işaretlenir. Hangi kurun gerçek olduğu açıkça görülür. Yıl sonundan sonra script tekrar çalıştırılınca bunlar gerçek kurlarla değişir.
- **Hafta sonuna denk gelen month-end.** 2025-05-31 Cumartesi gibi bir month-end için kur yoktur. Sonraki adımlarda month-end'den *önceki son kur* kullanılacak; bankalardaki standart uygulama budur.

**Önemli kod parçaları**

- Pencere döngüsü: her istek en fazla 93 gün kapsar, sonraki pencere bir öncekinin bittiği günün ertesi günü başlar; hiçbir gün iki kez çekilmez ya da atlanmaz.
- `merge(..., how="left")`: business day takviminden *left join* yapıldığı için NBP'de kuru olmayan günler de tabloda kalır. Önce `source` etiketlenir, sonra `ffill` (forward fill) son bilinen kuru aşağı doğru kopyalar.
- `except requests.RequestException`: ağ hatasında cache dosyası varsa onu korur; yoksa hata koduyla çıkar (sessizce devam etmez).

**Reddedilen alternatifler**

- Random-walk sentetik kurlar: inandırıcı değil; gerçek kurlar nbp.pl'den kontrol edilebilir.
- Her pipeline çalışmasında API çağırmak: yavaş, offline ve CI'da kırılır, sonuçlar değişebilir.
- `holidays` kütüphanesi: 28 tarih için ekstra dependency; açık liste anlatması daha kolay ve NBP ile doğrulandı.
- Her takvim günü için kur saklamak: hafta sonu mantığını gizler.
- Dönemi Kasım'da bitirmek: plandaki 24 month-end'i değiştirir; tahmini satırları etiketlemek daha şeffaf.

### Glossary (EN → TR)

| Term | Türkçe |
|---|---|
| mid rate | Ortalama kur (alış ve satışın ortası) |
| NBP Table A | Polonya Merkez Bankası'nın ana para birimleri için günlük ortalama kur tablosu |
| business day | İş günü |
| public holiday | Resmi tatil |
| month-end | Ay sonu |
| cache | Daha önce indirilen verinin saklanan kopyası |
| fallback | Asıl yol çalışmazsa kullanılan yedek yol |
| left join | Soldaki tablonun tüm satırlarını koruyan birleştirme |
| forward fill (`ffill`) | Boş değeri önceki son değerle doldurma |
| carried forward | İleriye taşınmış (son bilinen değerin tekrarı) |
| pagination | Veriyi parça parça (sayfa sayfa) çekme |
| HTTP status code | Sunucunun cevabının durumunu gösteren kod (200, 400, 404) |
| plausibility check | Değerin makul aralıkta olup olmadığı kontrolü |

### Interview questions

- Q: Why did you commit a data file to git? Isn't that bad practice?
  A: Usually generated data stays out of git, and mine does (`data/raw` is ignored). This file is small reference data from an external API. Committing it makes the pipeline reproducible and independent of the network.

- Q: How did you handle the API limit?
  A: NBP allows 93 days per request, so I loop over the period in 93-day windows and combine the results. A 404 for a window just means "no rates in it" and is not treated as an error.

- Q: A month-end falls on a Saturday. Which FX rate do you use?
  A: The last published rate on or before that date. Rates only exist for business days, so the join is "latest rate_date <= month-end", not an equality join.

- Q: How do you know your holiday list is right?
  A: I compared my calculated business days with the dates NBP really published rates on. The two sets were identical for the whole period up to the download date.

- Q: Some of your rates are not real. How do you deal with that?
  A: The period ends after the download date, so the last days carry the last published rate forward and are flagged in a `source` column. Nothing is hidden, a test checks that flagged rows only appear after the last real rate, and re-running the script replaces them.

- Q: What happens if the API is down when the pipeline runs?
  A: Nothing breaks. Only the fetch script talks to the API; if it fails and a cached file exists, it keeps the cache and warns. Without a cache it exits with an error rather than continuing with no data.
