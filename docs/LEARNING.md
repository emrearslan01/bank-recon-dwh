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

---

## Step 3 — Synthetic source data (clean, no breaks)

### English

**What we built**

- `generator/generate.py`: creates the six source CSV files in `data/raw/`.
- `tests/test_generator.py`: 12 tests (row counts, determinism, keys, business rules, NPL ratio, roll-forward).
- `python -m pipeline.run generate` as a new command.
- New `generator:` section in `config/settings.yaml` with every tunable number.

Result of one run (always the same, seed 42):

| File | Rows |
|---|---|
| `core_customers.csv` | 6,000 |
| `core_loans.csv` | 9,000 |
| `core_loan_balances.csv` | 153,826 |
| `core_transactions.csv` | 187,670 |
| `gl_entries.csv` | 153,826 |
| `fx_rates.csv` | 1,008 |

NPL ratio is between 3.6% and 4.9% in every one of the 24 months.

**Why this design**

- **Simulation instead of random numbers.** A random balance per month would not look like a loan. Each loan is walked month by month: pay the instalment, or miss it and become delinquent. Balances and transactions are produced by the *same* loop, so they cannot contradict each other. That is what makes later data quality checks meaningful.
- **Simulation starts at the loan's start date, even years before 2025.** On 2025-01-31 the portfolio must already contain old mortgages with reduced balances and some loans already in arrears. Only rows inside the reporting period are written to the CSVs.
- **A simple delinquency model.** A healthy loan misses a payment with a small monthly probability. A delinquent loan either *cures* (pays again; the more days past due, the less likely) or stays delinquent, and after 180+ days it can be written off. DPD at a month-end = days since the oldest unpaid due date. All probabilities are in `settings.yaml`; we tuned them until NPL landed at about 4%.
- **Principal-only transactions.** A REPAYMENT reduces the balance by exactly its amount. The annuity formula is used only to make the repayment plan realistic (small principal at the start, larger later). This keeps the key control simple: `previous balance − repayments = new balance`.
- **GL as month-end balance postings.** For every Core balance row the GL gets one entry: balance × NBP rate of the month-end, on account 14010 / 14020 / 14030. In this step Core and GL agree to the cent; Step 4 breaks that on purpose.
- **"Last rate on or before" the month-end.** 2025-05-31 is a Saturday, so it uses Friday's rate.
- **8% of loans pay on the last day of the month.** They are needed in Step 4: a CUT_OFF break is a repayment made on the last day that the GL books one month late.
- **Determinism.** One `numpy` random generator with seed 42 is passed to every function, and nothing depends on today's date. A test generates twice and compares SHA-256 hashes of all files.

**Key code**

```python
instalment = balance * monthly_rate / (1 - (1 + monthly_rate) ** -loan["term_months"])
...
interest = balance * monthly_rate
principal_part = round(instalment - interest, 2)
balance = round(balance - principal_part, 2)
```

Annuity: the instalment is constant, the interest part shrinks as the balance falls, so the principal part grows. Rounding to 2 decimals at every step keeps balances exact to the cent.

```python
if first_missed_due is None:
    if u_default < default_prob:      # healthy -> misses a payment
        first_missed_due = due
        pays = False
else:
    ...                               # delinquent -> write off / cure / stay
dpd = (snapshot - first_missed_due).days if first_missed_due else 0
```

The whole credit-risk state of a loan is one variable: the due date of the oldest unpaid instalment.

```python
eligible = fx[(fx["currency"] == currency) & (fx["rate_date"] <= snapshot)]
rate = eligible.sort_values("rate_date")["mid_rate"].iloc[-1]
```

The month-end rate rule: filter to dates on or before the month-end and take the last one.

**Alternatives rejected**

| Alternative | Why not |
|---|---|
| `Faker` for names and cities | Extra dependency; its output can change between versions, which breaks determinism. Short hand-written lists are enough. |
| Independent random balances per month | Balances would jump up and down and would not match the transactions. |
| Full accounting (interest accrual, double-entry GL) | Much more code that does not help answer the business question. The simplification is documented instead. |
| Vectorised numpy simulation | Faster, but a plain loop per loan reads like the business process and still runs in about 4 seconds. |
| Writing all transactions since 2015 | Millions of rows outside the reporting period; the roll-forward check works without them. |

### Türkçe

**Ne yaptık**

- `generator/generate.py`: `data/raw/` altına altı kaynak CSV dosyasını üretir.
- `tests/test_generator.py`: 12 test (satır sayıları, determinism, key'ler, iş kuralları, NPL ratio, roll-forward).
- Yeni komut: `python -m pipeline.run generate`.
- `config/settings.yaml` içinde ayarlanabilir tüm sayıları içeren yeni `generator:` bölümü.

Sonuç (seed 42 ile her zaman aynı): 6.000 müşteri, 9.000 kredi, 153.826 bakiye satırı, 187.670 transaction, 153.826 GL entry. NPL ratio 24 ayın hepsinde %3,6 ile %4,9 arasında.

**Neden bu tasarım**

- **Rastgele sayı yerine simülasyon.** Her ay için rastgele bir bakiye, krediye benzemez. Her kredi ay ay ilerletilir: taksit ödenir ya da ödenmez ve kredi gecikmeye düşer. Bakiyeler ve transaction'lar *aynı* döngüden çıktığı için birbiriyle çelişemez. Sonraki data quality kontrollerini anlamlı yapan şey budur.
- **Simülasyon kredinin başlangıç tarihinden başlar (2025'ten yıllar önce olabilir).** 2025-01-31'de portföyde bakiyesi azalmış eski mortgage'lar ve zaten gecikmede olan krediler bulunmalı. CSV'lere sadece raporlama dönemindeki satırlar yazılır.
- **Basit bir gecikme modeli.** Sağlıklı kredi küçük bir aylık olasılıkla taksiti kaçırır. Gecikmedeki kredi ya *cure* olur (tekrar öder; DPD arttıkça olasılık düşer) ya da gecikmede kalır; 180+ günden sonra write-off olabilir. Ay sonundaki DPD = ödenmemiş en eski vadenin üzerinden geçen gün sayısı. Tüm olasılıklar `settings.yaml` içinde; NPL yaklaşık %4 olana kadar ayarladık.
- **Sadece anapara içeren transaction'lar.** Bir REPAYMENT, bakiyeyi tam kendi tutarı kadar azaltır. Annuity formülü sadece ödeme planını gerçekçi yapmak için kullanılır. Böylece temel kontrol basit kalır: `önceki bakiye − repayment'lar = yeni bakiye`.
- **GL = ay sonu bakiye kayıtları.** Her Core bakiye satırı için GL'e bir entry yazılır: bakiye × ay sonu NBP kuru, 14010 / 14020 / 14030 hesabına. Bu adımda Core ve GL kuruşu kuruşuna tutar; Step 4 bunu bilerek bozar.
- **Month-end'de "o gün ya da öncesindeki son kur".** 2025-05-31 Cumartesi olduğu için Cuma'nın kuru kullanılır.
- **Kredilerin %8'i ayın son günü öder.** Step 4 için gerekli: CUT_OFF break'i, ayın son günü yapılan ve GL'in bir ay geç kaydettiği repayment'tır.
- **Determinism.** Seed 42 ile tek bir `numpy` random generator tüm fonksiyonlara verilir ve hiçbir şey bugünün tarihine bağlı değildir. Bir test veriyi iki kez üretip tüm dosyaların SHA-256 hash'lerini karşılaştırır.

**Önemli kod parçaları**

- Annuity formülü: taksit sabittir, bakiye düştükçe faiz kısmı küçülür, anapara kısmı büyür. Her adımda 2 ondalığa yuvarlamak bakiyeleri kuruşu kuruşuna doğru tutar.
- `first_missed_due`: bir kredinin tüm kredi riski durumu tek bir değişkendir: ödenmemiş en eski taksitin vade tarihi. DPD bundan hesaplanır.
- `rate_date <= snapshot` filtresi ve son satır: month-end kur kuralı.

**Reddedilen alternatifler**

- İsim ve şehirler için `Faker`: ekstra dependency; çıktısı versiyonlar arasında değişebilir ve determinism'i bozar.
- Her ay bağımsız rastgele bakiye: bakiyeler inip çıkar, transaction'larla uyuşmaz.
- Tam muhasebe (faiz tahakkuku, çift taraflı kayıt): iş sorusuna katkısı olmayan çok fazla kod. Onun yerine sadeleştirme belgelendi.
- Vectorised numpy simülasyonu: daha hızlı ama kredi başına düz döngü iş sürecini anlatır ve zaten yaklaşık 4 saniyede çalışır.
- 2015'ten beri tüm transaction'ları yazmak: dönem dışında milyonlarca satır; roll-forward kontrolü onlarsız da çalışır.

### Glossary (EN → TR)

| Term | Türkçe |
|---|---|
| principal | Anapara |
| instalment | Taksit |
| annuity | Eşit taksitli ödeme planı |
| amortisation | İtfa; bakiyenin ödemelerle azalması |
| outstanding balance | Kalan (ödenmemiş) bakiye |
| days past due (DPD) | Gecikme gün sayısı |
| delinquent | Gecikmede (taksiti ödenmemiş) |
| cure | Gecikmedeki kredinin tekrar düzenli ödemeye dönmesi |
| write-off | Kredinin zarar yazılarak bilançodan silinmesi |
| NPL (non-performing loan) | Takipteki kredi (DPD > 90) |
| NPL ratio | Takipteki kredi bakiyesi / toplam bakiye |
| disbursement | Kredinin kullandırılması |
| roll-forward | Önceki bakiye + hareketler = yeni bakiye kontrolü |
| seed | Rastgele sayı üretecinin başlangıç değeri |
| determinism | Aynı girdiyle her zaman aynı çıktı |
| grain | Tabloda bir satırın neyi temsil ettiği |
| log-normal distribution | Çoğu değerin medyana yakın, birkaçının çok büyük olduğu dağılım |

### Interview questions

- Q: How did you make the synthetic data realistic?
  A: I simulate every loan month by month with an annuity repayment plan and a small state machine for delinquency: healthy, delinquent, cured or written off. Balances and transactions come from the same loop, and I tuned the probabilities so the NPL ratio is about 4%.

- Q: How do you guarantee the same data on every run?
  A: A single seeded random generator, no dependence on the current date, sorted output and fixed line endings. A test runs the generator twice and compares file hashes.

- Q: What is a roll-forward check?
  A: Opening balance plus movements must equal closing balance. Here: last month's balance minus this month's repayments equals this month's balance. It proves that the balance table and the transaction table are consistent.

- Q: What is an NPL and how do you calculate the ratio?
  A: A non-performing loan is more than 90 days past due. The ratio is the balance of those loans divided by the total portfolio balance, both in PLN at the same month-end.

- Q: Which FX rate do you use to convert a balance to PLN?
  A: The NBP mid rate of the month-end, or the last published rate before it when the month-end is a weekend or holiday.

- Q: What did you simplify compared with a real bank?
  A: Transactions carry principal only (no interest postings), the GL holds one balance entry per loan per month instead of double-entry movements, and there are no prepayments or restructurings. The simplifications are documented at the top of the generator.

- Q: Why do some loans have no balance rows?
  A: They were fully repaid or written off before 2025. They stay in `core_loans` with status CLOSED or WRITTEN_OFF, as they would in a real core system.

---

## Step 4 — Deliberate breaks and ground truth

### English

**What we built**

- `generator/breaks.py`: takes the clean GL file from Step 3, injects errors and overwrites `data/raw/gl_entries.csv`.
- `data/ground_truth/breaks.csv`: the answer key with `loan_id, month_end, break_type, expected_diff_pln`.
- `tests/test_breaks.py`: 11 tests.
- `python -m pipeline.run generate` now runs both files: clean data first, then breaks.

Injected over 24 months:

| break_type | Count | What changes in the GL |
|---|---|---|
| `CUT_OFF` | 768 | Balance is too high by a repayment made on the last day of the month |
| `FX_RATE_DATE` | 737 | EUR/CHF balance converted with the rate of a day 1–5 business days away |
| `MISSING_IN_GL` | 457 | Entry removed |
| `DUPLICATE_POSTING` | 304 | Entry posted twice (second entry has a new `entry_id`) |
| `WRITE_OFF_TIMING` | 256 | GL keeps posting the last balance for 1–2 months after the write-off |
| `ORPHAN_GL` | 148 | Manual entry with empty `loan_ref` |
| `MANUAL_ADJUSTMENT` | 318 | Balance changed by ±10–60% with no trace (will be UNEXPLAINED) |
| *(noise)* | ~2% of rows | ±0.01–0.99 PLN, not in the answer key |

**Why this design**

- **Ground truth makes the project measurable.** Because we know exactly which loan-month has which error, Step 10 can calculate precision and recall of the reconciliation engine. Without an answer key we could only say "it looks right".
- **Sign convention: `diff = GL − Core`.** Positive means the GL shows more than Core. One convention, written at the top of the file and used in every later step.
- **Only the GL is changed.** Core stays the "source of truth" in this story; the errors come from the accounting process. This keeps the Core tests from Step 3 valid.
- **One break per loan-month.** A row that is already broken is never picked again (`free_rows`). Overlapping breaks would make the answer key ambiguous and the evaluation unfair.
- **Every break is larger than the tolerance.** An FX break on a tiny balance could produce a 0.30 PLN difference, which recon must treat as MATCHED. Such candidates are skipped, so the answer key only contains detectable breaks.
- **Separate random generator (`seed + 1`).** Changing a break rate must not change the Core data. With a shared generator, one extra random draw would shift every number after it.
- **`MANUAL_ADJUSTMENT` vs `UNEXPLAINED`.** The cause is known to us (it is in the answer key) but invisible in the data: the GL description still says "Month-end loan balance". A real reconciliation always has such a remainder; showing an honest 8–9% unexplained is more credible than 100%.
- **Exact shares instead of coin flips.** Each type picks `round(rows × rate)` rows per month. With per-row coin flips the first version gave 31% write-off timing instead of 40% purely by chance, so the selection was changed to an exact share.

**Known limitation:** December 2026 has no `FX_RATE_DATE` breaks. All rates after 18 December are carried forward (Step 2), so every "wrong day" within 5 business days has the same rate and no difference appears. Re-running `fetch_nbp.py` after year-end fixes this.

**Key code**

```python
def mark(view, row, break_type, new_gl_pln):
    view.at[row, "gl_pln"] = new_gl_pln
    view.at[row, "break_type"] = break_type
    view.at[row, "expected_diff"] = round(new_gl_pln - view.at[row, "core_pln"], 2)
```

Every in-place break goes through this one function: it changes the GL amount and writes the answer at the same moment, so the answer key cannot drift away from the data.

```python
correct = int(np.searchsorted(dates, np.datetime64(month), side="right")) - 1
wrong = correct + int(k)          # k in -5..-1, 1..5
```

`searchsorted` finds the position of the last rate date on or before the month-end in a sorted array. Moving `k` positions in that array means moving `k` *business days*, because the rate table only contains business days.

```python
rng = np.random.default_rng(settings["seed"] + 1)
```

**Alternatives rejected**

| Alternative | Why not |
|---|---|
| Inject breaks inside `generate.py` | Mixes "how a bank works" with "what went wrong". Two files are easier to explain and to test separately. |
| Break the Core side too | Then nothing is the reference and every difference has two possible causes. |
| Allow several breaks on one loan-month | Realistic, but precision/recall would need multi-label logic. Not worth the complexity. |
| Leave manual adjustments out of the answer key | We could not check that recon does *not* mislabel them as something else. |
| Keep a second "clean" GL file in `data/raw` | The pipeline must not have access to the answer; tests keep a clean copy in memory instead. |

### Türkçe

**Ne yaptık**

- `generator/breaks.py`: Step 3'teki temiz GL dosyasını alır, hataları ekler ve `data/raw/gl_entries.csv` dosyasının üzerine yazar.
- `data/ground_truth/breaks.csv`: cevap anahtarı (`loan_id, month_end, break_type, expected_diff_pln`).
- `tests/test_breaks.py`: 11 test.
- `python -m pipeline.run generate` artık iki dosyayı da çalıştırır: önce temiz veri, sonra break'ler.

24 ayda eklenenler: 768 `CUT_OFF`, 737 `FX_RATE_DATE`, 457 `MISSING_IN_GL`, 304 `DUPLICATE_POSTING`, 256 `WRITE_OFF_TIMING`, 148 `ORPHAN_GL`, 318 `MANUAL_ADJUSTMENT` ve satırların yaklaşık %2'sinde 1 PLN altı noise.

**Neden bu tasarım**

- **Ground truth projeyi ölçülebilir yapar.** Hangi kredi-ayda hangi hatanın olduğunu tam olarak bildiğimiz için Step 10'da reconciliation engine'in precision ve recall değerlerini hesaplayabiliriz. Cevap anahtarı olmasaydı sadece "doğru görünüyor" diyebilirdik.
- **İşaret kuralı: `diff = GL − Core`.** Pozitif değer, GL'in Core'dan fazla gösterdiği anlamına gelir. Tek kural; dosyanın başında yazılı ve sonraki her adımda kullanılır.
- **Sadece GL değişir.** Bu hikâyede Core "source of truth" olarak kalır; hatalar muhasebe sürecinden gelir. Böylece Step 3'teki Core testleri geçerli kalır.
- **Kredi-ay başına tek break.** Zaten bozulmuş bir satır tekrar seçilmez (`free_rows`). Üst üste binen break'ler cevap anahtarını belirsiz, değerlendirmeyi adaletsiz yapardı.
- **Her break tolerance'tan büyüktür.** Küçük bir bakiyedeki FX break'i 0,30 PLN fark üretebilir ve recon bunu MATCHED saymak zorundadır. Bu adaylar atlanır; cevap anahtarında sadece tespit edilebilir break'ler bulunur.
- **Ayrı random generator (`seed + 1`).** Bir break oranını değiştirmek Core verisini değiştirmemeli. Ortak generator'da fazladan tek bir rastgele çekiliş, sonraki bütün sayıları kaydırırdı.
- **`MANUAL_ADJUSTMENT` ve `UNEXPLAINED`.** Sebebi biz biliyoruz (cevap anahtarında var) ama veride görünmüyor: GL açıklaması hâlâ "Month-end loan balance". Gerçek bir reconciliation'da her zaman böyle bir kalan olur; dürüst bir %8–9 unexplained, %100'den daha inandırıcıdır.
- **Yazı-tura yerine kesin oranlar.** Her tip ayda `round(satır × oran)` kadar satır seçer. İlk versiyonda satır başına yazı-tura ile write-off timing şans eseri %40 yerine %31 çıktı; bu yüzden seçim kesin orana çevrildi.

**Bilinen kısıt:** Aralık 2026'da `FX_RATE_DATE` break'i yok. 18 Aralık'tan sonraki tüm kurlar carried forward (Step 2), yani 5 business day içindeki her "yanlış gün" aynı kura sahip ve fark oluşmuyor. Yıl sonundan sonra `fetch_nbp.py` tekrar çalıştırılınca düzelir.

**Önemli kod parçaları**

- `mark(...)`: yerinde yapılan her break bu tek fonksiyondan geçer; GL tutarını değiştirir ve cevabı aynı anda yazar. Böylece cevap anahtarı veriden kopamaz.
- `np.searchsorted(...)`: sıralı bir dizide month-end'e eşit ya da ondan önceki son kur tarihinin pozisyonunu bulur. Kur tablosunda sadece business day'ler olduğu için dizide `k` pozisyon ilerlemek `k` *business day* ilerlemek demektir.

**Reddedilen alternatifler**

- Break'leri `generate.py` içinde eklemek: "banka nasıl çalışır" ile "ne yanlış gitti"yi karıştırır.
- Core tarafını da bozmak: referans kalmaz, her farkın iki olası sebebi olur.
- Bir kredi-ayda birden fazla break: gerçekçi ama precision/recall için multi-label mantığı gerekir.
- Manual adjustment'ları cevap anahtarına yazmamak: recon'un bunları başka bir tip olarak *yanlış* etiketlemediğini kontrol edemezdik.
- `data/raw` içinde ikinci bir "temiz" GL dosyası tutmak: pipeline cevaba erişememeli; testler temiz kopyayı bellekte tutar.

### Glossary (EN → TR)

| Term | Türkçe |
|---|---|
| break | İki sistem arasındaki açıklanması gereken fark |
| ground truth | Gerçek cevap; neyin doğru olduğunu bildiğimiz etiketli veri |
| answer key | Cevap anahtarı |
| cut-off | Dönem kesimi; işlemin hangi döneme kaydedileceği sınırı |
| posting | Muhasebe kaydı atma |
| duplicate posting | Aynı kaydın iki kez atılması |
| orphan entry | Hiçbir krediye bağlı olmayan kayıt (sahipsiz) |
| manual adjustment | Elle yapılan düzeltme kaydı |
| tolerance | Kabul edilebilir fark sınırı (1 PLN) |
| rounding noise | Yuvarlama kaynaklı küçük farklar |
| sign convention | İşaret kuralı (farkın yönü) |
| precision | Bulunanların ne kadarı doğru |
| recall | Doğruların ne kadarı bulundu |
| source of truth | Doğru kabul edilen kaynak sistem |
| in place | Yerinde (yeni dosya oluşturmadan) değiştirme |

### Interview questions

- Q: Why did you inject errors on purpose?
  A: To have ground truth. A reconciliation engine on real data cannot be scored because nobody knows the true cause of every difference. With labelled synthetic breaks I can report precision and recall per break type.

- Q: What is a cut-off error?
  A: A transaction is booked in the wrong period. Here a repayment made on the last day of the month is already in Core but reaches the GL only next month, so the GL balance at month-end is too high by that amount.

- Q: How does the FX rate date break work?
  A: The GL converts an EUR or CHF balance with the rate of a neighbouring business day instead of the month-end rate. The original-currency amount is right, only the PLN value differs, usually by less than one percent.

- Q: Why is there an "unexplained" part? Isn't that a weakness?
  A: It is realistic. Manual corrections leave no pattern a rule can detect. A reconciliation that claims 100% explained usually hides something; I show the remainder and its size.

- Q: Why do the generator and the break injector use different random seeds?
  A: Isolation. I can change a break rate and the customers, loans and balances stay byte-identical, so tests of the Core data are not affected.

- Q: How do you make sure the answer key is correct?
  A: A test recomputes GL minus Core for every loan-month and compares it with `expected_diff_pln`. Rows without a break must differ by less than the tolerance.

---

## Step 5 — Source tables and loading with COPY

### English

**What we built**

- `sql/10_src_tables.sql`: six tables in the `src` schema, every table and column with a `COMMENT ON`.
- `pipeline/load.py`: loads each CSV with `COPY` and checks the row count.
- `python -m pipeline.run load`.
- `tests/conftest.py` (shared database fixture) and `tests/test_load.py` (10 tests).

All six files (about 500,000 rows) load in roughly one second.

**Why this design**

- **All `src` columns are `TEXT`.** The landing layer stores what the source delivered, nothing more. If a source file contains `2025-13-45` as a date, a typed table would reject the whole load at 2 a.m. With `TEXT` the load always succeeds and the bad value is found in staging, where we can count and report it.
- **`COPY` instead of `INSERT`.** `COPY` streams the whole file to the server in one command. Row-by-row inserts would need 500,000 round trips. `COPY ... FROM STDIN` (not `FROM 'file'`) because the file is on our machine, not inside the Docker container.
- **`TRUNCATE` + `COPY` = full reload.** Every run replaces the table content, so re-running can never create duplicates. For a small, fully regenerated dataset this is simpler and safer than incremental loading.
- **One transaction for all six tables.** If the fifth file fails, the first four are rolled back as well. The database never holds a mix of old and new files.
- **Row count check.** After each `COPY` the code compares `count(*)` with the number of rows in the file and raises an error on a mismatch. This is the simplest reconciliation control: "did everything arrive?"
- **Empty field → `NULL`.** In CSV format, `COPY` turns an empty unquoted field into `NULL`. Orphan GL entries therefore have `loan_ref IS NULL`, not an empty string. A test checks this.
- **Database tests skip when PostgreSQL is down.** The `db` fixture calls `pytest.skip`, so the pure-Python tests still run without Docker.

**Key code**

```python
copy_statement = sql.SQL(
    "COPY {} ({}) FROM STDIN WITH (FORMAT csv, HEADER true, ENCODING 'UTF8')"
).format(table_name, column_list)

with cur.copy(copy_statement) as copy:
    with open(path, "rb") as file:
        while block := file.read(1024 * 1024):
            copy.write(block)
```

- `sql.Identifier("src", table)` produces `"src"."core_loans"` with correct quoting. Table and column names cannot be query parameters (`%s` is only for values), so `psycopg.sql` is the safe way to put them into a statement.
- The file is read in 1 MB blocks, so memory use stays small whatever the file size.
- `:=` (the "walrus" operator) assigns and tests in one step: read a block, stop when it is empty.

```sql
DROP TABLE IF EXISTS src.core_loans CASCADE;
CREATE TABLE src.core_loans ( ... );
COMMENT ON COLUMN src.core_loans.interest_rate IS 'Annual interest rate as a fraction (0.0750 = 7.5%).';
```

Comments live in the database catalog. In Step 14 the data dictionary is generated from them, so documentation and schema cannot drift apart.

**Alternatives rejected**

| Alternative | Why not |
|---|---|
| Typed columns in `src` | One bad value stops the load, and the raw value is lost. |
| `pandas.to_sql` | Slow (INSERT-based), needs SQLAlchemy, and hides what is sent to the database. |
| `COPY FROM '/path/file.csv'` (server-side) | The server would need to see the file; that means mounting folders into the container. |
| Incremental load (only new rows) | Needs change tracking; unnecessary when all data is regenerated each run. |
| `CREATE TABLE IF NOT EXISTS` | A changed column list would silently not be applied. `DROP` + `CREATE` always matches the file. |

### Türkçe

**Ne yaptık**

- `sql/10_src_tables.sql`: `src` schema'sında altı tablo; her tablo ve kolon için `COMMENT ON`.
- `pipeline/load.py`: her CSV'yi `COPY` ile yükler ve satır sayısını kontrol eder.
- `python -m pipeline.run load`.
- `tests/conftest.py` (ortak veritabanı fixture'ı) ve `tests/test_load.py` (10 test).

Altı dosyanın tamamı (yaklaşık 500.000 satır) bir saniye civarında yükleniyor.

**Neden bu tasarım**

- **Tüm `src` kolonları `TEXT`.** Landing layer, kaynağın gönderdiğini aynen saklar. Kaynak dosyada tarih olarak `2025-13-45` gelirse typed bir tablo bütün yüklemeyi reddeder. `TEXT` ile yükleme her zaman başarılı olur, bozuk değer staging'de bulunur; orada sayıp raporlayabiliriz.
- **`INSERT` yerine `COPY`.** `COPY` tüm dosyayı tek komutla server'a akıtır. Satır satır insert 500.000 gidiş-dönüş demektir. `COPY ... FROM STDIN` kullanıyoruz (`FROM 'dosya'` değil), çünkü dosya bizim makinemizde, Docker container'ın içinde değil.
- **`TRUNCATE` + `COPY` = full reload.** Her çalıştırma tablonun içeriğini tamamen yeniler; tekrar çalıştırmak asla duplicate üretmez. Küçük ve her seferinde yeniden üretilen bir veri seti için incremental load'dan daha basit ve güvenlidir.
- **Altı tablo için tek transaction.** Beşinci dosya hata verirse ilk dört de geri alınır. Veritabanında asla eski ve yeni dosyaların karışımı kalmaz.
- **Row count kontrolü.** Her `COPY` sonrası `count(*)` ile dosyadaki satır sayısı karşılaştırılır; tutmazsa hata fırlatılır. En basit reconciliation kontrolü: "her şey geldi mi?"
- **Boş alan → `NULL`.** CSV formatında `COPY`, tırnaksız boş alanı `NULL` yapar. Orphan GL entry'lerinde `loan_ref IS NULL` olur, boş string değil. Bunu bir test kontrol eder.
- **PostgreSQL kapalıysa veritabanı testleri skip edilir.** `db` fixture'ı `pytest.skip` çağırır; saf Python testleri Docker olmadan da çalışır.

**Önemli kod parçaları**

- `sql.Identifier("src", table)`: `"src"."core_loans"` şeklinde doğru tırnaklanmış isim üretir. Tablo ve kolon adları query parameter olamaz (`%s` sadece değerler içindir); bunları güvenli şekilde SQL'e koymanın yolu `psycopg.sql`'dir.
- Dosya 1 MB'lık bloklarla okunur; dosya ne kadar büyük olursa olsun bellek kullanımı küçük kalır.
- `:=` (walrus operator): tek adımda atama ve kontrol yapar; bloğu oku, boşsa dur.
- `COMMENT ON`: açıklamalar veritabanı kataloğunda durur. Step 14'te data dictionary bunlardan üretilecek; dokümantasyon ile schema birbirinden kopamaz.

**Reddedilen alternatifler**

- `src` içinde typed kolonlar: tek bir bozuk değer yüklemeyi durdurur ve ham değer kaybolur.
- `pandas.to_sql`: yavaş (INSERT tabanlı), SQLAlchemy gerektirir ve veritabanına ne gönderildiğini gizler.
- Server-side `COPY FROM '/path/file.csv'`: server'ın dosyayı görmesi gerekir; klasörleri container'a mount etmek demektir.
- Incremental load: değişiklik takibi gerektirir; tüm veri her seferinde yeniden üretilirken gereksiz.
- `CREATE TABLE IF NOT EXISTS`: kolon listesi değişirse sessizce uygulanmaz. `DROP` + `CREATE` her zaman dosyayla aynıdır.

### Glossary (EN → TR)

| Term | Türkçe |
|---|---|
| landing layer / raw layer | Verinin kaynaktan geldiği haliyle saklandığı ilk katman |
| `COPY` | PostgreSQL'in toplu veri yükleme komutu |
| bulk load | Toplu yükleme |
| STDIN | Standart girdi; verinin client'tan akıtılması |
| `TRUNCATE` | Tablodaki tüm satırları hızlıca silme |
| full reload | Her seferinde tablonun tamamını yeniden yükleme |
| incremental load | Sadece yeni/değişen satırları yükleme |
| row count check | Satır sayısı kontrolü |
| `NULL` | Değer yok (boş string ile aynı şey değildir) |
| encoding (UTF-8) | Karakter kodlaması |
| identifier | Tablo/kolon adı gibi veritabanı nesne ismi |
| catalog | Veritabanının kendi nesneleri hakkındaki bilgi tabloları |
| fixture | Testlerin paylaştığı hazırlık kodu (pytest) |
| skip | Testi çalıştırmadan atlama |

### Interview questions

- Q: Why are all columns in your raw layer text?
  A: The raw layer should accept whatever the source sends. Type conversion happens in staging, where a bad value becomes a data quality finding instead of a failed load, and the original value is still available for investigation.

- Q: Why COPY and not INSERT?
  A: COPY is PostgreSQL's bulk-load path: one statement, data streamed in blocks, far less overhead per row. Half a million rows load in about a second.

- Q: What is the difference between COPY FROM STDIN and COPY FROM a file path?
  A: With a file path the *server* opens the file, so it must exist on the server and needs special privileges. FROM STDIN streams the data from the client, which is what you need when the database runs in Docker or in the cloud.

- Q: How do you make the load safe to re-run?
  A: TRUNCATE before COPY, all tables in one transaction, and a row count comparison at the end. A re-run gives the same state; a failure leaves the previous state untouched.

- Q: What is the difference between NULL and an empty string, and why does it matter here?
  A: NULL means "no value". GL entries without a loan must have `loan_ref IS NULL`, otherwise joins and `IS NULL` filters for orphan entries would behave differently. I test that empty CSV fields arrive as NULL.

- Q: How do you prevent SQL injection when the table name is a variable?
  A: Values go through query parameters. Names cannot, so I build them with `psycopg.sql.Identifier`, which quotes them correctly, and the table names come from a fixed list in the code.

---

## Step 6 — Staging layer

### English

**What we built**

- `sql/20_staging.sql`: six `staging` tables, one per `src` table, with real data types.
- `python -m pipeline.run transform`: runs the transformation SQL files in order (for now only staging).
- `tests/test_staging.py`: 16 tests (row counts equal `src`, column types, standardised codes, totals unchanged, NULLs kept, comments).

**Why this design**

- **Staging has one job: make the data usable.** Trim spaces, turn text into dates and numbers, put codes in upper case, turn empty text into `NULL`, add `loaded_at`. No joins, no filters, no calculations. Every `src` row becomes exactly one staging row, which is why "row count staging = row count src" is a valid test.
- **Why separate cleaning from modelling?** If a number in a report looks wrong, there are only three places to look: was it delivered wrong (`src`), converted wrong (`staging`), or modelled wrong (`dwh`)? With cleaning and business logic mixed in one query that question is much harder.
- **`NUMERIC(18,2)` for money, never `FLOAT`.** `FLOAT` is binary: `0.1 + 0.2` is `0.30000000000000004`. Over 150,000 rows these errors add up and a reconciliation to the grosz becomes impossible. `NUMERIC` stores decimal digits exactly. `(18,2)` means up to 18 digits in total, 2 after the decimal point.
- **`NUMERIC(8,4)` for rates.** NBP publishes rates with 4 decimals, and interest rates like 0.0750 need 4 as well.
- **`TIMESTAMP` for `txn_ts`, `TIMESTAMPTZ` for `loaded_at`.** A transaction time is "bank local time" as delivered by the source, so no time zone is attached. `loaded_at` is a technical moment in time and should be unambiguous, so it carries a time zone.
- **Explicit `CREATE TABLE` + `INSERT ... SELECT`.** `CREATE TABLE AS SELECT` would be shorter, but with the explicit form the target types and `NOT NULL` rules are written down and enforced.
- **A failed cast stops the step.** If `src` contains `abc` in an amount column, `::numeric` raises an error that names the value. For this project that is the right behaviour: loud failure instead of silently dropping rows.

**Key code**

```sql
INSERT INTO staging.core_loans
SELECT
    trim(loan_id),
    upper(trim(currency)),
    nullif(trim(principal), '')::numeric(18,2),
    nullif(trim(write_off_date), '')::date,
    now()
FROM src.core_loans;
```

Read each expression from the inside out: `trim` removes spaces, `nullif(x, '')` returns `NULL` when the text is empty (so the cast does not fail on `''`), and `::date` converts. `now()` returns the start time of the transaction, so every row of one run has the same `loaded_at`.

```python
# pipeline/run.py
TRANSFORM_FILES = ["20_staging.sql"]
```

The order of SQL files is a plain Python list. Later steps append `30_dwh_dimensions.sql` and `31_dwh_facts.sql`; the test fixture imports the same list, so tests always build the database the same way the pipeline does.

**Alternatives rejected**

| Alternative | Why not |
|---|---|
| Skip staging, cast inside the DWH queries | Mixes cleaning with business logic; every DWH query would repeat the same casts. |
| Views instead of tables | Casts would run again on every query, and `loaded_at` would be meaningless. |
| `FLOAT` / `DOUBLE PRECISION` for amounts | Rounding errors; unacceptable for accounting data. |
| Bad values → `NULL` with a "safe cast" function | Hides problems. A separate quarantine table would be the production answer; too much for this scope. |
| Constraints (PK, FK) in staging | A violation would stop the load before the data quality checks (Step 8) can measure and report it. Keys are enforced in the DWH. |

### Türkçe

**Ne yaptık**

- `sql/20_staging.sql`: her `src` tablosu için gerçek veri tiplerine sahip altı `staging` tablosu.
- `python -m pipeline.run transform`: transformation SQL dosyalarını sırayla çalıştırır (şimdilik sadece staging).
- `tests/test_staging.py`: 16 test (satır sayıları `src` ile aynı, kolon tipleri, standart kodlar, toplamlar değişmedi, NULL'lar korundu, comment'ler).

**Neden bu tasarım**

- **Staging'in tek işi veriyi kullanılabilir yapmak.** Boşlukları silmek, text'i tarih ve sayıya çevirmek, kodları büyük harfe çevirmek, boş text'i `NULL` yapmak, `loaded_at` eklemek. Join yok, filtre yok, hesaplama yok. Her `src` satırı tam olarak bir staging satırı olur; bu yüzden "staging satır sayısı = src satır sayısı" geçerli bir testtir.
- **Temizlik neden modellemeden ayrı?** Raporda bir sayı yanlış görünürse bakılacak sadece üç yer var: yanlış mı geldi (`src`), yanlış mı çevrildi (`staging`), yanlış mı modellendi (`dwh`)? Temizlik ve iş mantığı aynı sorguda karışıksa bu soruyu cevaplamak çok daha zordur.
- **Para için `NUMERIC(18,2)`, asla `FLOAT` değil.** `FLOAT` ikilik sistemde çalışır: `0.1 + 0.2` sonucu `0.30000000000000004` olur. 150.000 satırda bu hatalar birikir ve kuruşu kuruşuna reconciliation imkânsız hale gelir. `NUMERIC` ondalık basamakları tam olarak saklar. `(18,2)`: toplam 18 basamak, 2'si virgülden sonra.
- **Kurlar için `NUMERIC(8,4)`.** NBP kurları 4 ondalıkla yayınlar; 0.0750 gibi faiz oranları da 4 ondalık ister.
- **`txn_ts` için `TIMESTAMP`, `loaded_at` için `TIMESTAMPTZ`.** İşlem zamanı kaynağın verdiği "banka yerel saati"dir, time zone eklenmez. `loaded_at` teknik bir andır ve belirsiz olmamalıdır, bu yüzden time zone taşır.
- **Açık `CREATE TABLE` + `INSERT ... SELECT`.** `CREATE TABLE AS SELECT` daha kısa olurdu ama açık formda hedef tipler ve `NOT NULL` kuralları yazılıdır ve zorunlu kılınır.
- **Başarısız cast adımı durdurur.** `src` içinde tutar kolonunda `abc` varsa `::numeric` değeri gösteren bir hata verir. Bu proje için doğru davranış budur: satırları sessizce atmak yerine yüksek sesle hata vermek.

**Önemli kod parçaları**

- İfadeleri içten dışa oku: `trim` boşlukları siler, `nullif(x, '')` text boşsa `NULL` döner (böylece cast `''` üzerinde hata vermez), `::date` çevirir.
- `now()` transaction'ın başlangıç zamanını döner; bir çalıştırmadaki tüm satırlar aynı `loaded_at` değerine sahiptir.
- `TRANSFORM_FILES`: SQL dosyalarının sırası düz bir Python listesidir. Test fixture'ı aynı listeyi import eder; testler veritabanını pipeline ile aynı şekilde kurar.

**Reddedilen alternatifler**

- Staging'i atlayıp cast'leri DWH sorgularında yapmak: temizlik ile iş mantığını karıştırır, her sorguda aynı cast'ler tekrar eder.
- Tablo yerine view: cast'ler her sorguda yeniden çalışır, `loaded_at` anlamsız olur.
- Tutarlar için `FLOAT`: yuvarlama hataları; muhasebe verisi için kabul edilemez.
- "Safe cast" ile bozuk değerleri `NULL` yapmak: sorunları gizler. Production'da doğru cevap ayrı bir quarantine tablosudur; bu proje için fazla.
- Staging'de constraint (PK, FK): ihlal, data quality kontrolleri (Step 8) ölçüp raporlayamadan yüklemeyi durdurur. Key'ler DWH'de zorunlu kılınır.

### Glossary (EN → TR)

| Term | Türkçe |
|---|---|
| staging layer | Verinin temizlenip tiplendirildiği ara katman |
| cast | Bir veri tipini başka bir tipe çevirme (`::date`) |
| data type | Veri tipi |
| `NUMERIC` | Ondalık sayıları tam saklayan sayı tipi |
| floating point | Kayan noktalı sayı (yaklaşık saklar) |
| precision / scale | Toplam basamak sayısı / virgülden sonraki basamak sayısı |
| `trim` | Baştaki ve sondaki boşlukları silme |
| `nullif` | İki değer eşitse `NULL` döndüren fonksiyon |
| standardise | Standartlaştırma (ör. kodları büyük harfe çevirme) |
| time zone | Saat dilimi |
| `NOT NULL` constraint | Kolonun boş olamayacağı kuralı |
| business logic | İş mantığı (hesaplamalar, kurallar) |
| lineage | Verinin kaynaktan rapora izlediği yol |
| quarantine table | Bozuk satırların ayrıldığı tablo |

### Interview questions

- Q: What belongs in a staging layer and what does not?
  A: Technical cleaning only: types, trimming, code standardisation, NULL handling, load metadata. No joins, aggregations or business rules. One source row in, one staging row out.

- Q: Why not use FLOAT for money?
  A: Floats are binary approximations, so decimal amounts are not stored exactly and sums drift. Accounting data must balance to the cent, so I use NUMERIC with a fixed scale.

- Q: What does `nullif(trim(x), '')::date` do?
  A: Removes surrounding spaces, turns an empty string into NULL, then casts to a date. Without `nullif` an empty string would make the cast fail.

- Q: What happens when a value cannot be cast?
  A: The statement fails with an error that shows the value, and the transaction rolls back. I chose a loud failure. In production I would add a quarantine table so one bad row does not block the rest.

- Q: TIMESTAMP or TIMESTAMPTZ?
  A: TIMESTAMPTZ for moments that must be unambiguous, like load time. Plain TIMESTAMP when the source delivers a local time without zone information and I do not want to invent one.

- Q: How do you test a staging layer?
  A: Row counts equal the source, column types match an expected list, code columns contain only allowed values, and control totals (sum of amounts) are identical before and after the conversion.

---

## Step 7 — Data warehouse (star schema)

### English

**What we built**

- `sql/30_dwh_dimensions.sql`: `dim_date`, `dim_customer`, `dim_product`, `dim_currency`, `dim_loan`, and the helper table `fx_rate_daily`.
- `sql/31_dwh_facts.sql`: `fact_loan_balance`, `fact_transaction`, `fact_gl_balance`.
- Both files are part of `python -m pipeline.run transform`.
- `tests/test_dwh.py`: 29 tests (grain, referential integrity, row counts, measures, comments).

| Table | Rows | Grain (what is one row?) |
|---|---|---|
| `dim_date` | 730 | one calendar day |
| `dim_customer` | 6,000 | one customer |
| `dim_product` | 3 | one product |
| `dim_currency` | 3 | one currency |
| `dim_loan` | 9,000 | one loan |
| `fact_loan_balance` | 153,826 | one loan × one month-end (Core) |
| `fact_transaction` | 187,670 | one transaction |
| `fact_gl_balance` | 153,625 | one loan_ref × one month-end (GL) |

**Why this design**

- **Star schema.** Facts hold numbers and keys; dimensions hold descriptions. Every report is the same pattern: join the fact to the dimensions you need, filter, `GROUP BY`. Power BI is built for exactly this shape.
- **Grain first.** Before writing a fact table, say in one sentence what one row is. The primary key enforces it: `PRIMARY KEY (loan_sk, date_sk)` makes a second row for the same loan and month-end impossible.
- **Surrogate keys.** Facts join on integers created by the warehouse (`customer_sk`), not on source codes (`customer_id`). Reasons: the warehouse does not depend on how a source system builds its ids, integer joins are small and fast, and it is the base for keeping history later (slowly changing dimensions). `ORDER BY` in the insert makes the keys identical on every run.
- **`date_sk` as `YYYYMMDD`.** Still an integer surrogate key, but a human can read `20250131`.
- **`dim_loan` was added to the plan.** Status, start date and write-off date describe the loan, not a monthly balance. Without a loan dimension they would have to be copied into every fact row or fetched from staging.
- **`fx_rate_daily` helper table.** The rule "last NBP rate on or before the day" is written once. Every calendar day × currency gets a rate (PLN = 1), so facts use a plain equality join. The only day before the first published rate (2025-01-01) uses the first rate after it.
- **Two balance facts, one per system.** `fact_loan_balance` is what Core says, `fact_gl_balance` is what the GL says. They have the same grain on purpose, so Step 9 can join them row by row.
- **`entry_count` in the GL fact.** Aggregating entries loses detail; the count keeps the one detail the reconciliation needs (two entries where one is expected = possible duplicate).
- **Entries without `loan_ref` are left out of `fact_gl_balance`.** They cannot be assigned to a loan. They are not lost: Step 9 reads them from staging into `recon.orphan_gl`.
- **Foreign keys are declared.** PostgreSQL itself refuses a fact row that points to a missing dimension row.
- **Measures defined once.** `outstanding_pln`, `dpd_bucket` and `is_npl` are calculated here and nowhere else. This is the "one trusted definition" from the business problem: Risk and Finance read the same column.

**Key code**

```sql
LEFT JOIN LATERAL (
    SELECT r.mid_rate, r.rate_date
    FROM staging.fx_rates AS r
    WHERE r.currency = c.currency AND r.rate_date <= d.full_date
    ORDER BY r.rate_date DESC
    LIMIT 1
) AS before ON true
```

`LATERAL` lets the subquery use columns of the row to its left. Read it as a loop: "for each day and currency, find the newest rate that is not later than that day".

```sql
CASE
    WHEN b.days_past_due = 0   THEN '0'
    WHEN b.days_past_due <= 30 THEN '1-30'
    WHEN b.days_past_due <= 90 THEN '31-90'
    ELSE '90+'
END,
b.days_past_due > 90
```

`CASE` checks the conditions from top to bottom and stops at the first match, so `<= 30` already means "1 to 30".

```sql
JOIN dwh.dim_date AS d
  ON d.full_date = (date_trunc('month', g.posting_date) + interval '1 month - 1 day')::date
...
GROUP BY d.date_sk, l.loan_sk
```

Month-end of any date: go to the first day of its month, add one month, subtract one day.

**Alternatives rejected**

| Alternative | Why not |
|---|---|
| One wide flat table | Simple to query, but customer attributes repeat 150,000 times and there is no single place to define a measure. |
| Snowflake schema (dimensions split further) | More joins for no benefit at this size. |
| Natural keys in the facts | Couples the warehouse to source id formats and blocks history tracking. |
| Slowly changing dimension type 2 for loans | The source delivers only the final status, so there is no history to keep. Noted under "what I would do next". |
| FX conversion in every query | The rule would be written in many places and could drift apart. |
| Putting orphan GL entries in the fact with a dummy loan | Hides a data problem inside the model; reconciliation should show it openly. |

### Türkçe

**Ne yaptık**

- `sql/30_dwh_dimensions.sql`: `dim_date`, `dim_customer`, `dim_product`, `dim_currency`, `dim_loan` ve yardımcı tablo `fx_rate_daily`.
- `sql/31_dwh_facts.sql`: `fact_loan_balance`, `fact_transaction`, `fact_gl_balance`.
- İki dosya da `python -m pipeline.run transform` komutunun parçası.
- `tests/test_dwh.py`: 29 test (grain, referential integrity, satır sayıları, measure'lar, comment'ler).

**Neden bu tasarım**

- **Star schema.** Fact'ler sayıları ve key'leri, dimension'lar açıklamaları tutar. Her rapor aynı kalıptır: fact'i gereken dimension'larla join et, filtrele, `GROUP BY` yap. Power BI tam olarak bu şekil için tasarlanmıştır.
- **Önce grain.** Bir fact tablosu yazmadan önce bir satırın ne olduğunu tek cümleyle söyle. Primary key bunu zorunlu kılar: `PRIMARY KEY (loan_sk, date_sk)` aynı kredi ve month-end için ikinci bir satırı imkânsız yapar.
- **Surrogate key.** Fact'ler kaynak kodlarıyla (`customer_id`) değil, warehouse'un ürettiği integer'larla (`customer_sk`) join edilir. Nedenleri: warehouse kaynak sistemin id formatına bağımlı olmaz, integer join'ler küçük ve hızlıdır, ve ileride history tutmanın (slowly changing dimension) temelidir. Insert'teki `ORDER BY`, key'lerin her çalıştırmada aynı olmasını sağlar.
- **`date_sk` = `YYYYMMDD`.** Yine integer bir surrogate key ama `20250131` insan tarafından okunabilir.
- **`dim_loan` plana eklendi.** Status, başlangıç ve write-off tarihi krediyi tanımlar, aylık bakiyeyi değil. Kredi dimension'ı olmasaydı bunlar her fact satırına kopyalanmak ya da staging'den okunmak zorunda kalırdı.
- **`fx_rate_daily` yardımcı tablosu.** "O gün ya da öncesindeki son NBP kuru" kuralı tek bir yerde yazılır. Her takvim günü × currency için bir kur vardır (PLN = 1); fact'ler basit bir eşitlik join'i kullanır. İlk kurdan önceki tek gün (2025-01-01) kendisinden sonraki ilk kuru kullanır.
- **Her sistem için ayrı balance fact'i.** `fact_loan_balance` Core'un söylediği, `fact_gl_balance` GL'in söylediğidir. Bilerek aynı grain'e sahipler; Step 9 onları satır satır join edebilsin diye.
- **GL fact'inde `entry_count`.** Entry'leri toplamak detayı kaybettirir; sayaç, reconciliation'ın ihtiyaç duyduğu tek detayı korur (bir entry beklenirken iki entry = olası duplicate).
- **`loan_ref` olmayan entry'ler `fact_gl_balance` dışında kalır.** Bir krediye atanamazlar. Kaybolmazlar: Step 9 bunları staging'den `recon.orphan_gl` tablosuna alır.
- **Foreign key'ler tanımlı.** PostgreSQL, olmayan bir dimension satırına işaret eden fact satırını kendisi reddeder.
- **Measure'lar tek yerde tanımlı.** `outstanding_pln`, `dpd_bucket` ve `is_npl` burada hesaplanır, başka hiçbir yerde değil. Bu, iş problemindeki "tek güvenilir tanım"dır: Risk ve Finance aynı kolonu okur.

**Önemli kod parçaları**

- `LEFT JOIN LATERAL (...)`: alt sorgunun solundaki satırın kolonlarını kullanmasına izin verir. Döngü gibi oku: "her gün ve currency için, o günden sonra olmayan en yeni kuru bul".
- `CASE ... WHEN ... END`: koşulları yukarıdan aşağıya kontrol eder ve ilk eşleşmede durur; bu yüzden `<= 30` zaten "1 ile 30 arası" demektir.
- `date_trunc('month', x) + interval '1 month - 1 day'`: herhangi bir tarihin month-end'i; ayın ilk gününe git, bir ay ekle, bir gün çıkar.

**Reddedilen alternatifler**

- Tek geniş flat tablo: sorgusu basit ama müşteri bilgileri 150.000 kez tekrar eder ve measure tanımlamak için tek bir yer olmaz.
- Snowflake schema: bu boyutta faydası olmayan ekstra join'ler.
- Fact'lerde natural key: warehouse'u kaynak id formatına bağlar, history tutmayı engeller.
- Krediler için SCD type 2: kaynak sadece son status'u veriyor, tutulacak history yok. "What I would do next" altında not edildi.
- Her sorguda FX çevirme: kural birçok yere yazılır ve zamanla birbirinden farklılaşabilir.
- Orphan GL entry'lerini dummy bir krediyle fact'e koymak: veri problemini modelin içine gizler; reconciliation bunu açıkça göstermeli.

### Glossary (EN → TR)

| Term | Türkçe |
|---|---|
| star schema | Ortada fact, etrafında dimension'lar olan veri modeli |
| fact table | Ölçülen sayıları (measure) tutan tablo |
| dimension table | Açıklayıcı bilgileri tutan tablo |
| grain | Fact tablosunda bir satırın temsil ettiği şey |
| measure | Toplanabilen sayısal değer (bakiye, tutar) |
| surrogate key | Warehouse'un ürettiği anlamsız integer key |
| natural / business key | Kaynak sistemden gelen kimlik (`loan_id`) |
| primary key | Satırı tekil tanımlayan key |
| foreign key | Başka tablonun primary key'ine işaret eden kolon |
| referential integrity | Her foreign key'in gerçekten var olan bir satıra işaret etmesi |
| degenerate dimension | Fact içinde duran, kendi dimension tablosu olmayan kimlik (`txn_id`) |
| conformed dimension | Birden fazla fact'in ortak kullandığı dimension |
| slowly changing dimension (SCD) | Zamanla değişen dimension bilgisinin history'sini tutma yöntemi |
| snapshot fact | Belirli anlardaki durumu tutan fact (ay sonu bakiyesi) |
| lateral join | Soldaki her satır için alt sorgu çalıştıran join |
| aggregate | Toplulaştırma (`sum`, `count`) |

### Interview questions

- Q: What is the grain of your main fact table and why does it matter?
  A: One loan at one month-end. The grain decides which questions the table can answer and prevents double counting; I enforce it with a primary key on (loan_sk, date_sk).

- Q: Why surrogate keys instead of the source ids?
  A: They decouple the warehouse from the source systems, make joins compact, and allow several versions of the same business entity later (SCD type 2). The business key stays in the dimension as a normal column.

- Q: Star schema or snowflake?
  A: Star. Dimensions are denormalised, so a report needs one join per dimension. Snowflaking saves a little storage and costs readability and performance in BI tools.

- Q: Your balance fact is a snapshot. Can you sum it over time?
  A: No. Balances are semi-additive: you can add them across loans, products or customers for one month-end, but not across months. For a quarter you take the last month-end or an average.

- Q: Why do you have two balance facts?
  A: They are two measurements of the same thing from two systems, Core and GL. Keeping them separate with an identical grain lets me compare them row by row in the reconciliation.

- Q: How do you handle a month-end that falls on a weekend when converting currency?
  A: A helper table holds the rate to use for every calendar day: the last NBP rate on or before that day. Facts join on date and currency, so the rule exists in one place.

- Q: Where is NPL defined?
  A: Once, in `fact_loan_balance.is_npl` (`days_past_due > 90`). Every mart and report reads that column, so two departments cannot use two definitions.

- Q: What happens to GL entries without a loan reference?
  A: They are excluded from the loan-level GL fact, because they have no loan to attach to, and reported separately as orphan entries in the reconciliation. A test checks that the fact still contains every entry that does have a loan.

---

## Step 8 — Data quality checks

### English

**What we built**

- `sql/40_dq_checks.sql`: the table `dq.check_results` and 35 checks.
- `python -m pipeline.run dq`: runs the checks, prints the results, exits with code 1 if an ERROR check failed.
- `tests/test_dq.py`: 13 tests, 8 of them *negative tests* that corrupt data on purpose.

Result of a run: **35 checks — 32 passed, 3 warnings, 0 failed.**

| Group | Checks | Example |
|---|---|---|
| Not-null keys | 4 | `loan_id`, `snapshot_date` and balance are filled |
| Uniqueness | 5 | one row per loan per month-end |
| Referential integrity | 5 | every balance row belongs to an existing loan |
| Valid values | 8 | no negative balance; CHF only for mortgages |
| Consistency over time | 2 | DPD drop needs a repayment; balance roll-forward |
| FX rates | 3 | a rate exists for every EUR/CHF month-end |
| Row counts by layer | 5 | `src` = `staging` = `dwh` |
| GL findings (WARN) | 3 | entries without `loan_ref` |

The three warnings are real findings: 148 GL entries without a loan, 304 loan-months with two GL entries, 14 FX rates carried forward.

**Why this design**

- **One pattern for every check.** A check is a `SELECT` that counts the rows that *break* a rule. Zero means the rule holds. Because every check has the same shape, adding one is copy, paste, change the `WHERE`.
- **Results are data, not log lines.** They are stored in a table, so the web app, Power BI and tests can all read them, and we can see how quality changes from run to run.
- **Two severities.** `ERROR` means the numbers cannot be trusted (a duplicate loan would double the portfolio). `WARN` means "someone should look at this", but the pipeline continues. Without this split, either everything blocks or nothing does.
- **Exit code.** `dq` returns 1 when an ERROR check fails. In CI or a scheduler this stops the pipeline before a wrong report is published.
- **History with `run_id`.** `CREATE TABLE IF NOT EXISTS` (not `DROP`) keeps old runs. Each run takes `max(run_id) + 1`.
- **Checks after the DWH is built, in addition to constraints.** Primary and foreign keys in the DWH already block some errors. The checks still matter: they also cover staging (which has no constraints), business rules that constraints cannot express (roll-forward, DPD logic), and they *report* instead of just failing.
- **Negative tests.** A check that always says PASS is worthless, and you cannot tell from clean data. So the tests delete a customer, insert a duplicate loan, make a balance negative, remove FX rates... run the checks, expect FAIL, and roll the transaction back.

**Key code**

```sql
INSERT INTO dq.check_results (run_id, check_name, layer, table_name, severity, description, failed_rows)
SELECT run_id, 'balances_have_loan', 'staging', 'core_loan_balances', 'ERROR',
       'every balance row belongs to an existing loan',
       (SELECT count(*) FROM staging.core_loan_balances AS b
        LEFT JOIN staging.core_loans AS l USING (loan_id)
        WHERE l.loan_id IS NULL)
FROM dq_run;
```

`LEFT JOIN` keeps every balance row; where no loan matches, the loan columns are `NULL`. Counting those rows counts the orphans. This "anti-join" is the standard way to test referential integrity.

```sql
lag(f.days_past_due) OVER (PARTITION BY f.loan_sk ORDER BY f.date_sk) AS previous_dpd
```

A window function: for each row, look at the previous row *of the same loan* in date order. No self-join needed.

```sql
CREATE TEMP TABLE dq_run ON COMMIT DROP AS
SELECT coalesce(max(run_id), 0) + 1 AS run_id FROM dq.check_results;
```

Plain SQL has no variables, so the run number is kept in a one-row temporary table that disappears when the transaction ends. `coalesce` handles the very first run, when `max` returns `NULL`.

```python
try:
    db.execute(corruption)       # break the data
    db.execute(DQ_SQL)           # run all checks
    severity, failed_rows, status = latest(db)[check_name]
finally:
    db.rollback()                # undo everything
```

**Alternatives rejected**

| Alternative | Why not |
|---|---|
| Great Expectations / Soda / dbt tests | Good tools, but a lot of framework to learn and explain. 35 SQL statements show the same thinking and every line is readable. |
| Checks written in pandas | The data would have to leave the database; SQL runs where the data is. |
| Only database constraints | They stop the load on the first error and say nothing about how many rows are affected or about business rules. |
| One generic check function driven by a config table | Fewer lines, but the SQL of each check would be hidden behind an abstraction. |
| Stop the pipeline on any finding | The GL warnings are expected input for the reconciliation; blocking on them would make the project pointless. |

### Türkçe

**Ne yaptık**

- `sql/40_dq_checks.sql`: `dq.check_results` tablosu ve 35 kontrol.
- `python -m pipeline.run dq`: kontrolleri çalıştırır, sonuçları yazdırır, bir ERROR kontrolü başarısızsa exit code 1 ile çıkar.
- `tests/test_dq.py`: 13 test; 8'i veriyi bilerek bozan *negative test*.

Bir çalıştırmanın sonucu: **35 kontrol — 32 PASS, 3 WARN, 0 FAIL.** Üç uyarı gerçek bulgulardır: krediye bağlı olmayan 148 GL entry, iki GL entry'si olan 304 kredi-ay, carried forward 14 FX rate.

**Neden bu tasarım**

- **Her kontrol için tek kalıp.** Kontrol, bir kuralı *bozan* satırları sayan bir `SELECT`'tir. Sıfır, kuralın geçerli olduğu anlamına gelir. Hepsi aynı şekilde olduğu için yeni kontrol eklemek kopyala, yapıştır, `WHERE`'i değiştir demektir.
- **Sonuçlar log satırı değil, veridir.** Bir tabloda saklanır; web app, Power BI ve testler okuyabilir ve kalitenin çalıştırmadan çalıştırmaya nasıl değiştiği görülebilir.
- **İki severity.** `ERROR`: sayılara güvenilemez (duplicate bir kredi portföyü iki katına çıkarır). `WARN`: "birisi buna bakmalı", ama pipeline devam eder. Bu ayrım olmadan ya her şey bloklar ya hiçbir şey.
- **Exit code.** Bir ERROR kontrolü başarısız olursa `dq` 1 döner. CI'da ya da scheduler'da bu, yanlış rapor yayınlanmadan pipeline'ı durdurur.
- **`run_id` ile history.** `CREATE TABLE IF NOT EXISTS` (`DROP` değil) eski çalıştırmaları korur. Her çalıştırma `max(run_id) + 1` alır.
- **Constraint'lere ek olarak kontroller.** DWH'deki primary ve foreign key'ler bazı hataları zaten engeller. Kontroller yine de önemlidir: constraint'i olmayan staging'i de kapsar, constraint'lerin ifade edemediği iş kurallarını (roll-forward, DPD mantığı) kontrol eder ve sadece hata vermek yerine *raporlar*.
- **Negative test'ler.** Her zaman PASS diyen bir kontrol değersizdir ve bunu temiz veriden anlayamazsın. Bu yüzden testler bir müşteriyi siler, duplicate kredi ekler, bakiyeyi negatif yapar, FX rate'leri siler; kontrolleri çalıştırır, FAIL bekler ve transaction'ı rollback eder.

**Önemli kod parçaları**

- `LEFT JOIN ... WHERE l.loan_id IS NULL` (anti-join): `LEFT JOIN` her bakiye satırını tutar; eşleşen kredi yoksa kredi kolonları `NULL` olur. Bu satırları saymak orphan'ları saymaktır. Referential integrity testinin standart yoludur.
- `lag(...) OVER (PARTITION BY loan_sk ORDER BY date_sk)`: window function; her satır için *aynı kredinin* tarih sırasındaki önceki satırına bakar. Self-join gerekmez.
- `CREATE TEMP TABLE dq_run ON COMMIT DROP`: düz SQL'de değişken yoktur; run numarası transaction bitince kaybolan tek satırlık bir temporary table'da tutulur. `coalesce`, `max`'ın `NULL` döndüğü ilk çalıştırmayı halleder.

**Reddedilen alternatifler**

- Great Expectations / Soda / dbt tests: iyi araçlar ama öğrenilecek ve anlatılacak çok framework var. 35 SQL ifadesi aynı düşünceyi gösterir ve her satırı okunabilir.
- pandas ile kontroller: verinin veritabanından çıkması gerekir; SQL verinin olduğu yerde çalışır.
- Sadece veritabanı constraint'leri: ilk hatada yüklemeyi durdurur, kaç satırın etkilendiğini ya da iş kurallarını söylemez.
- Config tablosuyla çalışan tek bir generic kontrol fonksiyonu: daha az satır ama her kontrolün SQL'i bir soyutlamanın arkasına gizlenir.
- Her bulguda pipeline'ı durdurmak: GL uyarıları reconciliation için beklenen girdidir; bunlarda durmak projeyi anlamsız kılar.

### Glossary (EN → TR)

| Term | Türkçe |
|---|---|
| data quality (DQ) | Veri kalitesi |
| check / rule | Kontrol / kural |
| severity | Önem derecesi (ERROR, WARN) |
| failed rows | Kuralı bozan satır sayısı |
| completeness | Tamlık (değer eksik mi?) |
| uniqueness | Tekillik (duplicate var mı?) |
| validity | Geçerlilik (değer izin verilen aralıkta mı?) |
| consistency | Tutarlılık (değerler birbiriyle uyumlu mu?) |
| anti-join | Karşı tabloda eşi olmayan satırları bulan join |
| window function | Satırları gruplamadan komşu satırlara bakan fonksiyon (`lag`, `row_number`) |
| temporary table | Sadece o oturumda/transaction'da yaşayan tablo |
| exit code | Programın bitişte döndürdüğü kod (0 = başarılı) |
| negative test | Hatalı girdiyle sistemin hatayı yakaladığını doğrulayan test |
| control total | Katmanlar arası karşılaştırılan toplam/satır sayısı |

### Interview questions

- Q: Which data quality dimensions do your checks cover?
  A: Completeness (not-null keys), uniqueness (keys and grain), referential integrity, validity (allowed codes, no negative balances), consistency over time (roll-forward, DPD logic) and reconciliation between layers (row counts src, staging, dwh).

- Q: How is a check implemented?
  A: As one SQL statement that counts rows violating a rule and inserts the count into a results table with a name, layer, table and severity. Zero is a pass.

- Q: What is the difference between a constraint and a data quality check?
  A: A constraint prevents bad data from being stored and stops at the first violation. A check measures and reports: how many rows, in which layer, how severe. I use constraints in the DWH and checks across all layers.

- Q: Why two severity levels?
  A: Not every finding should block reporting. A duplicate loan must stop the pipeline; a GL entry without a loan reference is a finding for the reconciliation team. Only ERROR checks set a non-zero exit code.

- Q: How do you know your checks work?
  A: Negative tests. I corrupt the data inside a transaction, run the checks, assert the specific check reports FAIL, and roll back.

- Q: Explain the DPD consistency check.
  A: With `lag` I compare days past due with the previous month-end of the same loan. A drop of more than 31 days is only valid if the loan has a repayment in that month. Otherwise the arrears disappeared without a payment, which indicates a data error.

- Q: How would you extend this in production?
  A: Thresholds instead of only zero/non-zero, alerting on failures, trend monitoring using the stored history, and row-level samples of failed records for faster investigation.

---

## Step 9 — Reconciliation engine and waterfall

### English

**What we built**

- `sql/50_recon.sql`: `recon.loan_month`, `recon.orphan_gl`, `recon.waterfall`.
- `python -m pipeline.run recon` (about 2 seconds).
- `tests/test_recon.py`: 10 tests.

Result over all 24 months:

| break_type | Loan-months / entries | Sum of diff (PLN) |
|---|---|---|
| `MATCHED` | 151,242 | 20.01 |
| `MISSING_IN_GL` | 457 | −81,029,889.32 |
| `DUPLICATE_POSTING` | 304 | +54,527,101.86 |
| `WRITE_OFF_TIMING` | 256 | +33,997,959.81 |
| `CUT_OFF` | 768 | +1,076,966.54 |
| `FX_RATE_DATE` | 737 | −65,375.08 |
| `ORPHAN_GL` | 148 | +88,108.41 |
| `UNEXPLAINED` | 318 | +227,620.72 |

The waterfall closes exactly (Core + steps = GL) in every month.

**Why this design**

- **Reconcile at the lowest common grain.** Comparing only the monthly totals says "they differ by X" and nothing else. Worse, errors cancel out: a missing posting (−) and a duplicate (+) can hide each other. At loan × month-end level every difference has an owner.
- **`FULL OUTER JOIN`.** An inner join would silently drop exactly the interesting rows: balances missing in the GL and balances the GL still carries after a write-off. The full outer join keeps both; the missing side counts as 0.
- **Ordered rules, first match wins.** One `CASE` expression with the rules in a fixed order. Cheap, certain rules come first (within tolerance; no GL row), pattern-matching rules later, `UNEXPLAINED` last. Because exactly one branch fires, every loan-month has exactly one type and the types add up to the total gap.
- **Each rule tests a mechanism, not just a size.** `DUPLICATE_POSTING` needs two entries *and* GL = 2 × Core. `FX_RATE_DATE` recomputes the balance with the rates of the neighbouring business days and looks for the one that reproduces the GL amount. `CUT_OFF` looks for a real repayment on the last day with the same amount as the difference. That is why the explanation text can name the exact rate date or repayment.
- **Refinement of rule 4.** The plan said "Core status WRITTEN_OFF and GL > 0". `dim_loan.status` is the *final* status, so a loan written off in 2026 is already WRITTEN_OFF in its 2025 rows. The rule therefore also requires `write_off_date <= month_end`; otherwise an FX break in 2025 on such a loan would be mislabelled.
- **Orphans in their own table.** They have no loan, so they cannot be a row in `loan_month`. They enter the waterfall as their own step.
- **The waterfall is a control, not only a chart.** `GL_TOTAL` is read from the GL entries directly, not from the recon tables. If the recon lost or duplicated a row, `Core + steps` would not equal `GL_TOTAL` and a test fails.
- **`ROUNDING` step.** MATCHED rows still differ by up to 1 PLN. Their sum is small (20.01 PLN in total) but not zero, so it gets its own step; otherwise the waterfall would not close to the grosz.
- **Tolerance from `settings.yaml`.** The runner writes it to a one-row table `recon.settings`, and the SQL joins to it.

**Key code**

```sql
FROM dwh.fact_loan_balance AS core
FULL OUTER JOIN dwh.fact_gl_balance AS gl USING (loan_sk, date_sk)
...
coalesce(gl.gl_balance_pln, 0) - coalesce(core.outstanding_pln, 0) AS diff_pln
```

```sql
CASE
    WHEN abs(b.diff_pln) <= s.tolerance_pln                         THEN 'MATCHED'
    WHEN b.gl_entry_count = 0                                       THEN 'MISSING_IN_GL'
    WHEN b.gl_entry_count > 1
     AND abs(b.gl_balance_pln - 2 * b.core_balance_pln) <= s.tolerance_pln THEN 'DUPLICATE_POSTING'
    WHEN l.status = 'WRITTEN_OFF' AND l.write_off_date <= d.full_date
     AND b.gl_balance_pln > 0                                       THEN 'WRITE_OFF_TIMING'
    WHEN fx.rate_date IS NOT NULL                                   THEN 'FX_RATE_DATE'
    WHEN abs(b.diff_pln - r.repayment_pln) <= s.tolerance_pln       THEN 'CUT_OFF'
    ELSE 'UNEXPLAINED'
END
```

```sql
-- business days numbered 1, 2, 3 ... per currency
row_number() OVER (PARTITION BY currency ORDER BY rate_date) AS day_no
...
AND other.day_no BETWEEN correct_day.day_no - 5 AND correct_day.day_no + 5
AND abs(round(b.core_orig_ccy * other.mid_rate, 2) - b.gl_balance_pln) <= s.tolerance_pln
```

Numbering the business days turns "within 5 business days" into simple arithmetic; weekends and holidays are skipped automatically because they are not in the rate table.

**Alternatives rejected**

| Alternative | Why not |
|---|---|
| Reconcile only monthly totals | Shows the gap but cannot explain it; opposite errors cancel out. |
| Classify in Python with pandas | Works, but SQL keeps the logic next to the data and readable for Finance/Risk analysts. |
| Several break types per loan-month | Contributions would overlap and no longer add up to the gap. |
| Machine-learning classifier | Not explainable to an auditor. Rules give a reason per row. |
| A fuzzy rule like "difference under 1% on an FX loan = FX break" | Would also catch unrelated small differences; recomputing with real rates is exact. |

### Türkçe

**Ne yaptık**

- `sql/50_recon.sql`: `recon.loan_month`, `recon.orphan_gl`, `recon.waterfall`.
- `python -m pipeline.run recon` (yaklaşık 2 saniye).
- `tests/test_recon.py`: 10 test.

24 ayın toplamında: 151.242 `MATCHED`, 457 `MISSING_IN_GL`, 304 `DUPLICATE_POSTING`, 256 `WRITE_OFF_TIMING`, 768 `CUT_OFF`, 737 `FX_RATE_DATE`, 148 `ORPHAN_GL`, 318 `UNEXPLAINED`. Waterfall her ay tam kapanıyor (Core + basamaklar = GL).

**Neden bu tasarım**

- **En düşük ortak grain'de reconciliation.** Sadece aylık toplamları karşılaştırmak "X kadar fark var" der, başka bir şey demez. Daha kötüsü, hatalar birbirini götürür: eksik bir kayıt (−) ile duplicate (+) birbirini gizleyebilir. Kredi × month-end seviyesinde her farkın bir sahibi vardır.
- **`FULL OUTER JOIN`.** Inner join tam da ilginç satırları sessizce atardı: GL'de eksik olan bakiyeler ve write-off sonrası GL'in hâlâ taşıdığı bakiyeler. Full outer join ikisini de tutar; eksik taraf 0 sayılır.
- **Sıralı kurallar, ilk eşleşen kazanır.** Kuralların sabit sırayla durduğu tek bir `CASE`. Önce ucuz ve kesin kurallar (tolerance içinde; GL satırı yok), sonra örüntü arayan kurallar, en sonda `UNEXPLAINED`. Sadece bir dal çalıştığı için her kredi-ay tam bir tip alır ve tiplerin toplamı toplam farka eşit olur.
- **Her kural sadece büyüklüğü değil, mekanizmayı test eder.** `DUPLICATE_POSTING` için iki entry *ve* GL = 2 × Core gerekir. `FX_RATE_DATE`, bakiyeyi komşu business day'lerin kurlarıyla yeniden hesaplar ve GL tutarını veren kuru arar. `CUT_OFF`, ayın son gününde farkla aynı tutarda gerçek bir repayment arar. Bu yüzden explanation metni kur tarihini ya da repayment'ı tam olarak söyleyebilir.
- **Kural 4'te düzeltme.** Plan "Core status WRITTEN_OFF ve GL > 0" diyordu. `dim_loan.status` *son* durumdur; 2026'da write-off olan bir kredi 2025 satırlarında da WRITTEN_OFF görünür. Bu yüzden kural ayrıca `write_off_date <= month_end` ister; yoksa böyle bir kredideki 2025 FX break'i yanlış etiketlenirdi.
- **Orphan'lar kendi tablosunda.** Kredileri olmadığı için `loan_month` içinde satır olamazlar. Waterfall'a kendi basamaklarıyla girerler.
- **Waterfall sadece grafik değil, bir kontroldür.** `GL_TOTAL` recon tablolarından değil, doğrudan GL entry'lerinden okunur. Recon bir satır kaybetse ya da çoğaltsa `Core + basamaklar`, `GL_TOTAL`'e eşit olmaz ve test başarısız olur.
- **`ROUNDING` basamağı.** MATCHED satırlar yine de 1 PLN'e kadar farklı olabilir. Toplamları küçüktür (toplam 20,01 PLN) ama sıfır değildir; kendi basamağını alır, yoksa waterfall kuruşu kuruşuna kapanmaz.
- **Tolerance `settings.yaml`'dan gelir.** Runner bunu tek satırlık `recon.settings` tablosuna yazar, SQL bu tabloya join yapar.

**Önemli kod parçaları**

- `FULL OUTER JOIN ... USING (loan_sk, date_sk)` ve `coalesce(..., 0)`: iki tarafı yan yana koyar, eksik tarafı 0 yapar.
- `CASE ... WHEN ... END`: kurallar yukarıdan aşağıya denenir, ilk doğru olan kazanır; sıra önemlidir.
- `row_number() OVER (PARTITION BY currency ORDER BY rate_date)`: business day'leri 1, 2, 3 diye numaralandırır. "5 business day içinde" basit bir çıkarma işlemine dönüşür; hafta sonları ve tatiller kur tablosunda olmadığı için kendiliğinden atlanır.
- `LEFT JOIN LATERAL (... LIMIT 1)`: her satır için küçük bir arama; GL tutarını veren en yakın günü bulur.

**Reddedilen alternatifler**

- Sadece aylık toplamları karşılaştırmak: farkı gösterir ama açıklayamaz; zıt hatalar birbirini götürür.
- Sınıflandırmayı pandas ile yapmak: çalışır ama SQL mantığı verinin yanında ve Finance/Risk analistleri için okunabilir tutar.
- Bir kredi-aya birden fazla break tipi: katkılar üst üste biner, toplamları farka eşit olmaz.
- Machine learning classifier: denetçiye açıklanamaz. Kurallar her satır için bir sebep verir.
- "FX kredide %1'den küçük fark = FX break" gibi bulanık bir kural: alakasız küçük farkları da yakalar; gerçek kurlarla yeniden hesaplamak kesindir.

### Glossary (EN → TR)

| Term | Türkçe |
|---|---|
| reconciliation | Mutabakat; iki kaynağın karşılaştırılıp farkların açıklanması |
| break | Açıklanması gereken fark |
| matched | Eşleşen (fark tolerance içinde) |
| unexplained | Açıklanamayan |
| full outer join | İki tarafın tüm satırlarını tutan join |
| first match wins | İlk eşleşen kural geçerlidir |
| waterfall chart | Bir toplamdan diğerine basamak basamak giden grafik |
| contribution | Katkı (bir tipin toplam farka etkisi) |
| control | Kontrol; sonucun doğruluğunu kanıtlayan bağımsız karşılaştırma |
| netting / offsetting | Zıt yönlü farkların birbirini götürmesi |
| lowest common grain | İki kaynağın ortak en detaylı seviyesi |
| audit trail | Denetim izi; her sonucun nedenine geri gidebilme |
| rule-based | Kural tabanlı |

### Interview questions

- Q: How does your reconciliation work?
  A: I bring Core and GL to the same grain, loan by month-end, join them with a full outer join, compute GL minus Core, and classify each row with an ordered list of rules. Entries without a loan go to a separate orphan table. A waterfall per month shows Core total, each break type's contribution and the GL total.

- Q: Why not just compare the totals?
  A: Totals tell you that there is a gap, not why, and opposite errors offset each other. In my data the net gap is small compared with the gross differences: about −81 million missing and +54 million duplicated.

- Q: Why does the order of the rules matter?
  A: A row can satisfy several rules. For example a missing GL entry on an FX loan must be MISSING_IN_GL, not an FX problem. I put the most certain rules first and the catch-all last.

- Q: How do you detect that the GL used the wrong FX rate date?
  A: I recompute the PLN balance with the NBP rate of each of the five business days before and after the month-end. If one of them reproduces the GL amount within 1 PLN, that is the break, and I report which date was used.

- Q: How do you know the reconciliation itself is correct?
  A: Two ways. Structurally: the waterfall must close exactly every month, with the GL total taken independently from the GL entries. And for accuracy: I compare the classification with the ground truth from the break generator (Step 10).

- Q: What is in "unexplained"?
  A: Differences that match no rule, here manual balance adjustments with no trace in the data. I report them openly with count and amount; in a real bank they would be the work list for an accountant.

- Q: Why a tolerance of 1 PLN?
  A: Rounding in FX conversion creates differences of a few grosz that nobody should investigate. The tolerance is a parameter in the settings file; differences inside it are shown as a separate ROUNDING step so the waterfall still closes.

---

## Step 10 — Evaluating the reconciliation

### English

**What we built**

- `pipeline/evaluate.py`: compares the reconciliation result with the ground truth.
- `python -m pipeline.run evaluate`: prints the scores and writes `docs/recon_evaluation.md`.
- `tests/test_evaluate.py`: 4 tests for the *Done when* criteria.

Result:

| Break type | Injected | Detected | Correct | Precision | Recall |
|---|---:|---:|---:|---:|---:|
| `MISSING_IN_GL` | 457 | 457 | 457 | 1.000 | 1.000 |
| `DUPLICATE_POSTING` | 304 | 304 | 304 | 1.000 | 1.000 |
| `WRITE_OFF_TIMING` | 256 | 256 | 256 | 1.000 | 1.000 |
| `FX_RATE_DATE` | 737 | 737 | 737 | 1.000 | 1.000 |
| `CUT_OFF` | 768 | 768 | 768 | 1.000 | 1.000 |
| `ORPHAN_GL` | 148 | 148 | 148 | 1.000 | 1.000 |
| `UNEXPLAINED` | 318 | 318 | 318 | 1.000 | 1.000 |

**91.6% of the gross gap is explained** (target 85–95%). Per month it ranges from 75.2% to 96.8%.

**Why this design**

- **Precision and recall, not just accuracy.** 98% of all loan-months are MATCHED. An engine that labels *everything* MATCHED would be 98% "accurate" and useless. Precision and recall per break type ignore the huge MATCHED class and ask the two questions that matter: when the engine says "duplicate", is it right (precision)? Of all real duplicates, how many did it find (recall)?
- **Gross gap, not net gap.** Explained % is calculated on absolute differences. Signed, the gap is only +8.8 million PLN because −81 million of missing postings and +88 million of duplicates and late write-offs cancel out. The gross gap is about 194 million. The net figure is what management sees in the totals; the gross figure is the real amount of work.
- **`MANUAL_ADJUSTMENT` ↔ `UNEXPLAINED`.** For a manual adjustment the correct output of a rule engine is "I cannot explain this". So UNEXPLAINED also gets a precision and recall: it shows that the engine does not *invent* an explanation for something it cannot know.
- **Rows that are not in the answer key are expected to be MATCHED.** This is how false positives are caught: if rounding noise were labelled as a break, precision would drop.
- **Orphans are matched on month and amount**, because they have no loan id.
- **The report is generated, not written by hand.** The README will quote numbers from `docs/recon_evaluation.md`. If the logic changes, re-running the command updates the numbers; they cannot go stale.

**Being honest about 1.000**

A perfect score looks suspicious, and an interviewer will ask. The honest answer:

- The breaks are synthetic. The generator and the detection rules were written from the same definitions.
- Each loan-month has at most one break, and every break is larger than the tolerance.
- So the score proves that the rules are *implemented correctly* and do not confuse one type with another, including in the presence of rounding noise and 318 unexplainable adjustments.
- It does **not** predict the score on real data, where breaks overlap, causes are unknown and new patterns appear. There the realistic workflow is: unexplained items go to accountants, their findings become new rules, and the explained share grows over time.

This paragraph is also in the generated report.

**Key code**

```python
true_positives = int((predicted & expected).sum())
precision = true_positives / predicted.sum()   # of what I flagged, how much is right
recall    = true_positives / expected.sum()    # of what exists, how much I found
```

```python
loans = found.merge(truth_loans, on=["loan_id", "month_end"], how="outer")
loans["expected"] = loans["expected"].fillna("MATCHED")   # not in the answer key = no break
```

An outer merge keeps both kinds of mistake visible: rows the engine flagged that are not in the truth (false positives) and truth rows the engine did not flag (false negatives).

```python
gross = breaks["diff_pln"].abs().sum()
unexplained = breaks.loc[breaks["predicted"] == "UNEXPLAINED", "diff_pln"].abs().sum()
explained_pct = 100 * (gross - unexplained) / gross
```

**Alternatives rejected**

| Alternative | Why not |
|---|---|
| Overall accuracy as the headline | Dominated by the 98% MATCHED rows; hides poor break detection. |
| Explained % on signed amounts | Offsetting errors make it meaningless (could even exceed 100%). |
| Explained % by count of breaks | A 2 PLN FX difference would weigh the same as a 500,000 PLN missing posting. |
| scikit-learn `classification_report` | A whole dependency for two divisions; writing them out is clearer. |
| Tuning rules until every month is 85–95% | Overfitting to synthetic data. The overall figure meets the target; monthly variation is reported. |

### Türkçe

**Ne yaptık**

- `pipeline/evaluate.py`: reconciliation sonucunu ground truth ile karşılaştırır.
- `python -m pipeline.run evaluate`: skorları yazdırır ve `docs/recon_evaluation.md` raporunu üretir.
- `tests/test_evaluate.py`: *Done when* kriterleri için 4 test.

Sonuç: yedi tipin hepsinde precision 1,000 ve recall 1,000. **Gross gap'in %91,6'sı açıklanıyor** (hedef %85–95). Ay bazında %75,2 ile %96,8 arasında değişiyor.

**Neden bu tasarım**

- **Sadece accuracy değil, precision ve recall.** Kredi-ayların %98'i MATCHED. *Her şeye* MATCHED diyen bir motor %98 "accurate" olurdu ama işe yaramazdı. Tip bazında precision ve recall, devasa MATCHED sınıfını yok sayar ve önemli iki soruyu sorar: motor "duplicate" dediğinde haklı mı (precision)? Gerçek duplicate'lerin kaçını buldu (recall)?
- **Net gap değil, gross gap.** Açıklanan % mutlak farklar üzerinden hesaplanır. İşaretli toplamda fark sadece +8,8 milyon PLN'dir, çünkü −81 milyonluk eksik kayıtlar ile +88 milyonluk duplicate ve geç write-off'lar birbirini götürür. Gross gap yaklaşık 194 milyondur. Net rakam yönetimin toplamlarda gördüğüdür; gross rakam gerçek iş yüküdür.
- **`MANUAL_ADJUSTMENT` ↔ `UNEXPLAINED`.** Manuel düzeltme için kural motorunun doğru çıktısı "bunu açıklayamıyorum"dur. Bu yüzden UNEXPLAINED için de precision ve recall hesaplanır: motorun bilemeyeceği bir şey için açıklama *uydurmadığını* gösterir.
- **Cevap anahtarında olmayan satırların MATCHED olması beklenir.** False positive'ler böyle yakalanır: rounding noise bir break olarak etiketlenseydi precision düşerdi.
- **Orphan'lar ay ve tutar üzerinden eşleştirilir**, çünkü loan id'leri yoktur.
- **Rapor elle yazılmaz, üretilir.** README sayıları `docs/recon_evaluation.md`'den alacak. Mantık değişirse komutu tekrar çalıştırmak sayıları günceller; eskimiş rakam kalmaz.

**1,000 konusunda dürüst olmak**

Mükemmel skor şüpheli görünür ve mülakatta sorulur. Dürüst cevap:

- Break'ler sentetik. Generator ve tespit kuralları aynı tanımlardan yazıldı.
- Her kredi-ayda en fazla bir break var ve her break tolerance'tan büyük.
- Yani skor, kuralların *doğru implement edildiğini* ve bir tipi diğeriyle karıştırmadığını kanıtlar; rounding noise ve 318 açıklanamaz düzeltme varken bile.
- Gerçek verideki skoru **tahmin etmez**; orada break'ler üst üste biner, sebepler bilinmez, yeni örüntüler çıkar. Gerçekçi iş akışı: unexplained kalemler muhasebecilere gider, bulguları yeni kurallara dönüşür ve açıklanan pay zamanla artar.

**Önemli kod parçaları**

- `precision = TP / predicted`, `recall = TP / expected`: işaretlediklerimin ne kadarı doğru; var olanların ne kadarını buldum.
- `merge(..., how="outer")` + `fillna("MATCHED")`: iki tür hatayı da görünür tutar; motorun işaretlediği ama gerçekte olmayanlar (false positive) ve gerçekte olup motorun işaretlemedikleri (false negative).
- `abs().sum()`: gross gap; işaretler birbirini götürmesin diye mutlak değer.

**Reddedilen alternatifler**

- Başlık metriği olarak genel accuracy: %98 MATCHED satırların etkisinde kalır, kötü break tespitini gizler.
- İşaretli tutarlarla açıklanan %: birbirini götüren hatalar yüzünden anlamsız olur (%100'ü bile geçebilir).
- Break adedine göre açıklanan %: 2 PLN'lik FX farkı ile 500.000 PLN'lik eksik kayıt aynı ağırlıkta olur.
- scikit-learn `classification_report`: iki bölme işlemi için koca bir dependency.
- Her ay %85–95 çıkana kadar kuralları ayarlamak: sentetik veriye overfitting. Genel rakam hedefi tutuyor; aylık değişim raporlanıyor.

### Glossary (EN → TR)

| Term | Türkçe |
|---|---|
| evaluation | Değerlendirme |
| precision | Kesinlik: işaretlenenlerin ne kadarı doğru |
| recall | Duyarlılık: doğruların ne kadarı bulundu |
| accuracy | Doğruluk: tüm etiketlerin ne kadarı doğru |
| true positive (TP) | Doğru tespit |
| false positive (FP) | Yanlış alarm |
| false negative (FN) | Kaçırılan vaka |
| class imbalance | Sınıf dengesizliği (bir sınıfın çok baskın olması) |
| gross gap | Mutlak farkların toplamı |
| net gap | İşaretli farkların toplamı |
| offsetting | Zıt yönlü farkların birbirini götürmesi |
| overfitting | Modelin/kuralların eldeki veriye aşırı uyması |
| synthetic data | Sentetik (üretilmiş) veri |
| headline metric | Başlık metriği (özetin en önemli rakamı) |

### Interview questions

- Q: Your precision and recall are 1.0. Isn't that too good to be true?
  A: On this data it is expected. The breaks are synthetic, each loan-month has one break, and the detection rules were written from the same definitions as the generator. The score validates the implementation and shows that break types are not confused with each other or with rounding noise. On real data I would expect lower scores, overlapping causes, and an iterative process of turning unexplained items into rules.

- Q: Why not report accuracy?
  A: Class imbalance. 98% of loan-months are matched, so a useless engine that never flags anything would score 98%. Precision and recall per break type measure the thing we care about.

- Q: Explain precision and recall with an example from your project.
  A: For duplicate postings: precision asks, of the 304 loan-months I labelled as duplicates, how many really were. Recall asks, of the 304 duplicates the generator injected, how many I found. High precision means accountants do not waste time on false alarms; high recall means nothing slips through.

- Q: What does "91.6% explained" mean exactly?
  A: Of the sum of absolute Core-vs-GL differences outside the 1 PLN tolerance, 91.6% is assigned to a named cause. The remaining 8.4% is labelled unexplained. I use absolute values because signed differences cancel out.

- Q: What is the difference between the gross and the net gap?
  A: Net is GL minus Core in total, +8.8 million PLN here. Gross is the sum of absolute differences, about 194 million. The net number hides that large opposite errors exist.

- Q: How would you evaluate a reconciliation on real data, where there is no ground truth?
  A: Sample-based review by accountants to estimate precision, tracking the unexplained share and its ageing over time, and back-testing new rules on historical months before switching them on.

---

## Step 11 — Marts and export

### English

**What we built**

- `sql/60_marts.sql`: seven mart tables.
- `pipeline/export.py`: writes 13 tables as Parquet (web app) and CSV (Power BI).
- `python -m pipeline.run export` and `python -m pipeline.run all` (the whole pipeline in about 30 seconds).
- `tests/test_marts.py`: 10 tests.

| Mart | Rows | Used for |
|---|---|---|
| `mart.portfolio_monthly` | 144 | Portfolio and NPL by month, product, segment, currency |
| `mart.dpd_distribution` | 96 | Balance by days-past-due bucket |
| `mart.recon_summary` | 24 | Core total, GL total, gap, explained % per month |
| `mart.recon_waterfall` | 240 | Waterfall chart |
| `mart.recon_breaks` | 2,988 | Drill-down list of breaks |
| `mart.recon_loan_history` | 40,655 | Core vs GL over time for a selected loan |
| `mart.dq_latest` | 35 | Data quality screen |

Also exported: `fact_loan_balance` and the five dimensions (for the SQL playground and the Power BI star schema).

**Why this design**

- **Marts are shaped for the question, not for the data.** A chart of "portfolio by product over time" should read 144 pre-aggregated rows, not join and aggregate 150,000 fact rows in the browser. Each mart answers one screen.
- **No new business rules in marts.** NPL is defined in the fact, break types in the recon. Marts only aggregate and rename. Tests prove it: every mart total equals the total of the table below it.
- **Labels instead of keys.** Marts contain `product = 'MORTGAGE'`, not `product_sk = 1`. A reporting table should be readable without joins.
- **`npl_ratio` is stored, but with a warning.** A ratio cannot be averaged or summed. For a total you divide `sum(npl_balance_pln)` by `sum(balance_pln)`. That is why both amounts are in the mart next to the ratio, and the column comment says so.
- **`recon_summary` shows both gaps.** `net_gap_pln` (GL − Core) is what management sees; `gross_gap_pln` (sum of absolute differences) is what must be explained. `explained_pct` uses the gross gap, the same definition as the evaluation report.
- **`recon_loan_history` was added.** The app needs "click a loan → its Core vs GL history". Only loans with at least one break are included, which keeps the file at 40,000 rows instead of 154,000.
- **Parquet for the app, CSV for Power BI.** Parquet is columnar and compressed (the 154,000-row fact is 3 MB instead of 9 MB) and carries data types; DuckDB-WASM reads it directly. CSV is what a business user can open anywhere.
- **Types are simplified for the browser.** `NUMERIC` becomes `float`, and integers become 32-bit. JavaScript turns 64-bit integers into `BigInt`, which chart libraries cannot plot. The exact values stay in PostgreSQL; the files are for display.
- **Exports are committed to git** (about 16 MB). Someone who clones the repository can start the app without Docker, and Power BI can be built from the CSVs directly.
- **Fixed `ORDER BY` in every export.** Without it PostgreSQL may return rows in any order and the files would differ between runs.

**Key code**

```sql
round(sum(f.outstanding_pln) / sum(sum(f.outstanding_pln)) OVER (PARTITION BY d.full_date), 6) AS balance_share
```

`sum(sum(...)) OVER (...)`: the inner `sum` is the normal `GROUP BY` aggregate (balance of one bucket); the outer `sum ... OVER` adds those bucket totals up per month. Bucket ÷ month total = share.

```sql
sum(abs(diff_pln)) FILTER (WHERE break_type <> 'UNEXPLAINED') AS explained_pln
```

`FILTER` restricts one aggregate without a `CASE` and without a second query.

```python
if isinstance(values.iloc[0], Decimal):
    frame[column] = frame[column].astype(float)
elif pd.api.types.is_integer_dtype(frame[column]):
    frame[column] = frame[column].astype("int32")
```

```python
steps = [check, generator.main, breaks.main, load, transform, dq, recon, evaluate, export]
for step in steps:
    step()
```

`all` is just the list of step functions called in order. If the data quality step finds an ERROR it exits, and nothing after it runs.

**Alternatives rejected**

| Alternative | Why not |
|---|---|
| Let the app aggregate the fact table itself | Slower first load and the same SQL repeated in every chart. |
| Views instead of mart tables | Fine in a live warehouse; here the marts are exported to files anyway, and tables are tested once. |
| Export JSON | Larger, no types, and the SQL playground needs a columnar format DuckDB can query. |
| Keep `NUMERIC` (decimal) in Parquet | Arrives in JavaScript as a special decimal object; every chart would need conversion code. |
| Export files only in CI, not in git | Cleaner repository, but then nothing works without running the pipeline first. |

### Türkçe

**Ne yaptık**

- `sql/60_marts.sql`: yedi mart tablosu.
- `pipeline/export.py`: 13 tabloyu Parquet (web app) ve CSV (Power BI) olarak yazar.
- `python -m pipeline.run export` ve `python -m pipeline.run all` (tüm pipeline yaklaşık 30 saniye).
- `tests/test_marts.py`: 10 test.

Mart'lar: `portfolio_monthly` (144 satır), `dpd_distribution` (96), `recon_summary` (24), `recon_waterfall` (240), `recon_breaks` (2.988), `recon_loan_history` (40.655), `dq_latest` (35). Ayrıca `fact_loan_balance` ve beş dimension da export edilir (SQL playground ve Power BI star schema için).

**Neden bu tasarım**

- **Mart'lar veriye göre değil, soruya göre şekillenir.** "Ürüne göre portföyün zaman içindeki seyri" grafiği, tarayıcıda 150.000 fact satırını join edip toplamak yerine önceden toplanmış 144 satırı okumalı. Her mart bir ekrana cevap verir.
- **Mart'larda yeni iş kuralı yok.** NPL fact'te, break tipleri recon'da tanımlı. Mart'lar sadece toplar ve yeniden adlandırır. Testler bunu kanıtlar: her mart toplamı altındaki tablonun toplamına eşittir.
- **Key yerine etiket.** Mart'larda `product_sk = 1` değil, `product = 'MORTGAGE'` bulunur. Raporlama tablosu join'siz okunabilmelidir.
- **`npl_ratio` saklanır ama uyarıyla.** Oranın ortalaması ya da toplamı alınamaz. Toplam için `sum(npl_balance_pln)` değeri `sum(balance_pln)` değerine bölünür. Bu yüzden iki tutar da oranın yanında durur ve kolon comment'i bunu söyler.
- **`recon_summary` iki farkı da gösterir.** `net_gap_pln` (GL − Core) yönetimin gördüğüdür; `gross_gap_pln` (mutlak farkların toplamı) açıklanması gerekendir. `explained_pct` gross gap'i kullanır; evaluation raporuyla aynı tanım.
- **`recon_loan_history` eklendi.** App "bir krediye tıkla → Core ve GL geçmişi" özelliğine ihtiyaç duyuyor. Sadece en az bir break'i olan krediler dahildir; dosya 154.000 yerine 40.000 satırda kalır.
- **App için Parquet, Power BI için CSV.** Parquet columnar ve sıkıştırılmıştır (154.000 satırlık fact 9 MB yerine 3 MB) ve veri tiplerini taşır; DuckDB-WASM doğrudan okur. CSV ise bir iş kullanıcısının her yerde açabildiği formattır.
- **Tipler tarayıcı için sadeleştirilir.** `NUMERIC` → `float`, integer'lar 32-bit olur. JavaScript 64-bit integer'ları `BigInt`'e çevirir ve grafik kütüphaneleri bunu çizemez. Kesin değerler PostgreSQL'de kalır; dosyalar gösterim içindir.
- **Export dosyaları git'e commit edilir** (yaklaşık 16 MB). Repo'yu klonlayan biri Docker olmadan app'i başlatabilir, Power BI doğrudan CSV'lerden kurulabilir.
- **Her export'ta sabit `ORDER BY`.** Olmasaydı PostgreSQL satırları herhangi bir sırada döndürebilir, dosyalar çalıştırmalar arasında farklı olurdu.

**Önemli kod parçaları**

- `sum(sum(...)) OVER (PARTITION BY ...)`: içteki `sum` normal `GROUP BY` toplamıdır (bir bucket'ın bakiyesi); dıştaki `sum ... OVER` bu bucket toplamlarını ay bazında toplar. Bucket ÷ ay toplamı = pay.
- `FILTER (WHERE ...)`: tek bir aggregate'i `CASE` yazmadan ve ikinci bir sorgu olmadan kısıtlar.
- `steps = [...]; for step in steps: step()`: `all` komutu, adım fonksiyonlarının sırayla çağrıldığı bir listeden ibarettir. Data quality adımı ERROR bulursa çıkar ve sonrası çalışmaz.

**Reddedilen alternatifler**

- App'in fact tablosunu kendisinin toplaması: ilk yükleme yavaşlar ve aynı SQL her grafikte tekrar eder.
- Mart tabloları yerine view: canlı bir warehouse'ta uygundur; burada mart'lar zaten dosyaya export ediliyor.
- JSON export: daha büyük, tip bilgisi yok ve SQL playground DuckDB'nin sorgulayabileceği columnar bir format ister.
- Parquet'te `NUMERIC` (decimal) tutmak: JavaScript'e özel bir decimal nesnesi olarak gelir; her grafik dönüştürme kodu ister.
- Export dosyalarını sadece CI'da üretmek: repo daha temiz olur ama pipeline çalıştırılmadan hiçbir şey çalışmaz.

### Glossary (EN → TR)

| Term | Türkçe |
|---|---|
| data mart | Belirli bir rapor/kullanıcı grubu için hazırlanmış özet tablo |
| pre-aggregated | Önceden toplulaştırılmış |
| drill-down | Özetten detaya inme |
| additive measure | Her boyutta toplanabilen ölçü (tutar) |
| semi-additive measure | Zaman boyunca toplanamayan ölçü (bakiye) |
| non-additive measure | Hiç toplanamayan ölçü (oran) |
| ratio | Oran |
| Parquet | Columnar, sıkıştırılmış dosya formatı |
| columnar storage | Verinin satır satır değil, kolon kolon saklanması |
| compression | Sıkıştırma |
| `FILTER` clause | Aggregate'i belirli satırlarla sınırlayan ifade |
| orchestration | Pipeline adımlarını sırayla çalıştırma |
| end-to-end | Baştan sona |
| denormalised | Join gerektirmeyecek şekilde birleştirilmiş |

### Interview questions

- Q: What is the difference between the DWH layer and the mart layer?
  A: The DWH is the detailed, modelled data at its natural grain, reusable for any question. Marts are aggregated and denormalised for specific reports. Business definitions live in the DWH; marts only reshape.

- Q: Your mart stores an NPL ratio. What is the danger?
  A: Ratios are non-additive. Averaging the ratio over products gives a wrong total because the products have different sizes. I keep numerator and denominator in the mart and compute totals as sum over sum.

- Q: Why Parquet for the web app?
  A: It is columnar and compressed, so files are small and only the needed columns are read; it keeps data types; and DuckDB can run SQL on it directly in the browser.

- Q: How do you know the marts are right?
  A: Tie-out tests: each mart total equals the total of the fact or recon table it is built from, the DPD shares sum to one, and the net gap equals the sum of the breaks plus rounding.

- Q: What does `python -m pipeline.run all` do?
  A: It runs the full pipeline in order: connection check, data generation, break injection, load, staging and DWH build, data quality checks, reconciliation, evaluation, marts and export. It stops if a data quality ERROR check fails.

- Q: Why is the exported amount a float when you insisted on NUMERIC in the database?
  A: The database is the system of record and stays exact. The export is a presentation copy for a browser, where floats are what charts expect; a float holds amounts of this size exactly enough for display.

---

## Step 12 — React app

### English

**What we built**

A static web app in `app/` with five screens. It reads the exported Parquet files with DuckDB-WASM: a real SQL database that runs inside the browser tab. There is no backend.

| File | Job |
|---|---|
| `src/db.js` | Starts DuckDB-WASM, loads the 13 Parquet files as tables, `runQuery(sql)` |
| `src/useQuery.js` | React hook: run a query, give back `rows`, `loading`, `error` |
| `src/format.js` | Number formatting and readable labels for codes |
| `src/App.jsx` | Header, menu, month selector, routes, loading and error state |
| `src/pages/Overview.jsx` | KPI cards, portfolio by product, NPL ratio, days past due |
| `src/pages/Reconciliation.jsx` | Gap bridge (waterfall), breaks by type, loan list, loan history |
| `src/pages/DataQuality.jsx` | The 35 check results with filters |
| `src/pages/SqlPlayground.jsx` | Free SQL with example queries |
| `src/pages/About.jsx` | Business problem, architecture, headline numbers |
| `src/components/` | KPI card, chart card, table, status badge, tooltip |
| `src/styles.css` | All styling, plain CSS with variables, light and dark |

Run it (Windows PowerShell or Linux):

```
cd app
npm install
npm run dev
```

**Why this design**

- **DuckDB-WASM instead of a backend.** The app is a folder of static files, so GitHub Pages can host it for free and it cannot go down. Every chart is a SQL query that a visitor can read; the SQL playground lets them write their own.
- **Each screen queries the marts.** For example the KPI cards read `portfolio_monthly` (144 rows). The browser does display work; the business rules stay in PostgreSQL.
- **One hook, `useQuery(sql)`.** A page writes SQL and gets rows. When the selected month changes, the SQL text changes and the hook runs again. No state library is needed.
- **DuckDB is bundled with the app, not loaded from a CDN.** Vite's `?url` import copies the `.wasm` and worker files into the build. The app then depends on no other website.
- **Version 1.28.0 is pinned on purpose.** Version 1.29 downloads its Parquet reader from `extensions.duckdb.org` at run time. That is a hidden dependency on another server (and it fails behind a company proxy). In 1.28.0 the Parquet reader is built in.
- **Numbers come back as plain JavaScript numbers.** `sum()` of an integer column is a 128-bit integer in DuckDB; JavaScript cannot plot it. `db.open({ query: { castBigIntToDouble: true, castDecimalToDouble: true } })` converts them. Our largest value (about 1e9) is far below the exact range of a double (9e15).
- **The waterfall shows the gap, not the totals.** Core and GL totals are about 1.18 billion PLN; the break types are a few million. On one scale every step would be an invisible sliver. So the totals are KPI cards, and the chart starts at 0 (= Core total), adds each break type and ends at the net gap (= GL − Core).
- **Loan history has two charts.** The Core and GL lines of one loan overlap, because the difference is tiny next to the balance. A second small chart below shows only the difference with its own scale. Two charts, not one chart with two y-axes: a dual axis lets the reader compare things that are not comparable.
- **Colour has a fixed job.** Blue / orange / green always mean Mortgage / Consumer / SME loan. Blue and red mean the sign of a difference (GL above / below Core). Green, yellow and red status colours are used only for PASS / WARN / FAIL, always with an icon and the word, so the screen also works for colour-blind readers.
- **Every chart has a "Show data" button.** The same numbers as a table: exact values, and readable by a screen reader.
- **`HashRouter`.** URLs look like `/#/reconciliation`. GitHub Pages serves only real files; a path like `/reconciliation` would return 404 after a page reload. Everything after `#` never reaches the server.
- **`base: './'` in `vite.config.js`.** All file paths in the build are relative, so the app works under `https://user.github.io/repo-name/` as well as on `localhost`.
- **Plain CSS with variables.** Colours are defined once in `:root`; dark mode is one block that overrides them. No CSS framework to learn or explain.

**Key code**

```js
const response = await fetch(`${import.meta.env.BASE_URL}data/${name}.parquet`)
await db.registerFileBuffer(`${name}.parquet`, new Uint8Array(await response.arrayBuffer()))
await connection.query(`CREATE TABLE ${name} AS SELECT * FROM '${name}.parquet'`)
```

Download the file, hand its bytes to DuckDB under a file name, then create a table from it. After this the Parquet file is an ordinary SQL table.

```js
export function useQuery(sql) {
  const [state, setState] = useState({ rows: [], columns: [], loading: true, error: null })
  useEffect(() => { /* runQuery(sql).then(setState) */ }, [sql])
  return state
}
```

`[sql]` is the dependency list: React runs the effect again only when the SQL text changes.

```js
range: [Math.min(start, running), Math.max(start, running)]
```

A waterfall bar "floats": it does not start at zero. Recharts draws a bar from `range[0]` to `range[1]` when the value is an array of two numbers. `start` is the running total before the step, `running` after it.

```js
return `'${String(value).replaceAll("'", "''")}'`
```

`sqlText` puts a value into SQL text safely by doubling single quotes. (Here the database is the visitor's own browser copy, so there is nothing to attack, but the habit is right.)

**How it was checked**

- `npm run build` succeeds; the production build was opened in Chromium with Playwright.
- All five screens render with real data and no console errors; month switch, break-type drill-down, loan history, filters, all five example queries and the SQL error message were clicked through.
- Checked in light and dark mode and at phone width (390 px, no horizontal scrolling).
- Screenshots are in `docs/img/`.

### Türkçe

**Ne yaptık**

`app/` klasöründe beş ekranlı statik bir web uygulaması. Export edilen Parquet dosyalarını DuckDB-WASM ile okuyor: tarayıcı sekmesinin içinde çalışan gerçek bir SQL veritabanı. Backend yok.

Çalıştırmak için: `cd app`, `npm install`, `npm run dev`.

**Neden böyle tasarladık**

- **Backend yerine DuckDB-WASM.** Uygulama statik dosyalardan oluşuyor; GitHub Pages ücretsiz barındırır ve çökecek bir sunucu yoktur. Her grafik, ziyaretçinin okuyabileceği bir SQL query'sidir; SQL playground'da kendi query'sini de yazabilir.
- **Her ekran mart tablolarını sorgular.** Örneğin KPI kartları `portfolio_monthly` tablosunu (144 satır) okur. Tarayıcı sadece gösterim yapar; iş kuralları PostgreSQL'de kalır.
- **Tek hook: `useQuery(sql)`.** Sayfa SQL yazar, satırları alır. Seçili ay değişince SQL metni değişir ve hook tekrar çalışır. State kütüphanesine gerek yok.
- **DuckDB uygulamayla birlikte paketlenir, CDN'den yüklenmez.** Vite'ın `?url` import'u `.wasm` ve worker dosyalarını build'e kopyalar. Uygulama başka hiçbir siteye bağımlı değildir.
- **1.28.0 sürümü bilerek sabitlendi.** 1.29 sürümü Parquet okuyucusunu çalışma anında `extensions.duckdb.org` adresinden indirir. Bu gizli bir dış bağımlılıktır (şirket proxy'si arkasında da çalışmaz). 1.28.0'da Parquet okuyucu gömülüdür.
- **Sayılar normal JavaScript number olarak gelir.** Integer bir kolonun `sum()` sonucu DuckDB'de 128-bit integer'dır; JavaScript bunu çizemez. `castBigIntToDouble` ve `castDecimalToDouble` ayarları dönüştürür. En büyük değerimiz (yaklaşık 1e9), double'ın tam hassasiyet sınırının (9e15) çok altında.
- **Waterfall toplamları değil, farkı gösterir.** Core ve GL toplamları yaklaşık 1,18 milyar PLN; break tipleri birkaç milyon. Aynı ölçekte adımlar görünmez olurdu. Bu yüzden toplamlar KPI kartında; grafik 0'dan (= Core toplamı) başlar, her break tipini ekler ve net gap'te (= GL − Core) biter.
- **Kredi geçmişinde iki grafik var.** Tek bir kredinin Core ve GL çizgileri üst üste biner, çünkü fark bakiyeye göre çok küçüktür. Alttaki küçük grafik sadece farkı kendi ölçeğiyle gösterir. İki y-eksenli tek grafik değil, iki ayrı grafik: dual axis, karşılaştırılamayan şeyleri karşılaştırılabilir gibi gösterir.
- **Rengin sabit bir görevi var.** Mavi / turuncu / yeşil her zaman Mortgage / Consumer / SME loan. Mavi ve kırmızı farkın işaretini gösterir (GL, Core'un üstünde / altında). Status renkleri sadece PASS / WARN / FAIL için kullanılır ve her zaman ikon + kelime ile birlikte gelir; böylece renk körü okuyucu için de çalışır.
- **Her grafikte "Show data" butonu var.** Aynı sayılar tablo olarak: kesin değerler ve screen reader ile okunabilir.
- **`HashRouter`.** URL'ler `/#/reconciliation` şeklindedir. GitHub Pages sadece gerçek dosyaları sunar; `/reconciliation` gibi bir path sayfa yenilenince 404 dönerdi. `#` işaretinden sonrası sunucuya hiç gitmez.
- **`vite.config.js` içinde `base: './'`.** Build'deki tüm dosya yolları relative'dir; uygulama hem `https://user.github.io/repo-adı/` altında hem `localhost`'ta çalışır.
- **Değişkenli düz CSS.** Renkler `:root` içinde bir kez tanımlanır; dark mode bunları ezen tek bir bloktur. Öğrenilecek ve açıklanacak bir CSS framework'ü yok.

**Nasıl kontrol edildi**

- `npm run build` başarılı; production build Playwright ile Chromium'da açıldı.
- Beş ekran da gerçek veriyle, console hatası olmadan çalışıyor; ay değiştirme, break tipi drill-down, kredi geçmişi, filtreler, beş örnek query ve SQL hata mesajı tek tek tıklanarak denendi.
- Light ve dark mode'da ve telefon genişliğinde (390 px, yatay kaydırma yok) kontrol edildi.
- Ekran görüntüleri `docs/img/` altında.

### Glossary (EN → TR)

| English | Türkçe |
|---|---|
| static site | statik site (sunucu tarafında kod çalışmaz) |
| WebAssembly (WASM) | tarayıcıda çalışan derlenmiş kod formatı |
| web worker | sayfayı dondurmadan arka planda çalışan script |
| bundle | paketlemek (dosyaları build'e dahil etmek) |
| hook | React'te state ve yan etki mantığını taşıyan fonksiyon |
| dependency array | bağımlılık listesi (effect ne zaman tekrar çalışır) |
| hash routing | `#` sonrası ile sayfa yönlendirme |
| waterfall / bridge chart | şelale / köprü grafiği |
| drill-down | özetten detaya inme |
| dual axis | çift y-ekseni |
| colour-blind safe | renk körlüğüne uygun |
| pinned version | sabitlenmiş sürüm |

### Interview questions

**Q: Why does the app have no backend?**
A: The data is a monthly snapshot of about 4 MB. DuckDB-WASM can query it in the browser, so the app is only static files. Hosting is free, nothing can go down, and a visitor can run their own SQL safely because they only query their own copy.

**Q: What is DuckDB-WASM and how does the data get into it?**
A: DuckDB is an analytical SQL database compiled to WebAssembly, so it runs in a browser tab inside a web worker. The app downloads each Parquet file with `fetch`, registers the bytes as a file, and runs `CREATE TABLE ... AS SELECT * FROM 'file.parquet'`.

**Q: Why did you pin DuckDB-WASM to 1.28.0?**
A: In 1.29 the Parquet reader is an extension that is downloaded from `extensions.duckdb.org` when the first Parquet file is read. I found this because the app hung in a network that blocks that host. I wanted an app with no hidden run-time dependencies, so I use the version where Parquet is built in.

**Q: Why is your waterfall chart not drawn from the Core total to the GL total?**
A: The totals are about 1.18 billion PLN and the steps are millions. On a zero-based scale the steps would be thinner than a pixel, and cutting the axis would exaggerate them. I show the totals as numbers and chart only the gap: from 0 through each break type to the net difference.

**Q: Why two charts for the loan history instead of a second y-axis?**
A: With two y-axes the picture depends on how the two scales are chosen, so the reader can be led to any conclusion. Two charts under each other, sharing the time axis, show the balance and the difference honestly, each on its own scale.

**Q: How do you make sure colour is not the only way to read a chart?**
A: Every chart with more than one series has a legend, every mark has a tooltip, every chart has a table view, and status always has an icon and a word next to the colour. The series colours are chosen to stay distinguishable with colour blindness.

**Q: What does `useEffect(..., [sql])` do in your hook?**
A: It runs the query after the component renders, and again only when the SQL string changes. Changing the month in the header changes the SQL text of each query, so the screens refresh by themselves.

**Q: Why `HashRouter` and `base: './'`?**
A: Both are for GitHub Pages. It serves files from a sub-path (`/repo-name/`) and knows nothing about client-side routes. Relative asset paths solve the sub-path, and hash URLs solve the routing because the part after `#` is never sent to the server.

---

## Step 13 — GitHub Actions

### English

**What we built**

- `.github/workflows/pipeline.yml`: on every push, runs the whole pipeline against PostgreSQL 16, checks that the result is reproducible, runs the tests, and builds the React app.
- `.github/workflows/deploy-app.yml`: on every push to `main`, builds the app and publishes it to GitHub Pages.

One-time setup in GitHub: Settings → Pages → Source: **GitHub Actions**.

**Why this design**

- **CI proves "it works on a clean machine".** The runner starts with nothing: no `.venv`, no database, no generated data. If the pipeline passes there, anyone who clones the repository can run it.
- **A real PostgreSQL, not a mock.** `services: postgres` starts the same `postgres:16` image as `docker-compose.yml`. The SQL is the product, so it must run on the real database.
- **The health check matters.** A container that has started is not yet a database that accepts connections. `--health-cmd pg_isready` makes the job wait until it does.
- **Connection settings come from environment variables.** `pipeline/db.py` reads `PGHOST`, `PGUSER`, … Locally they come from `.env`; in CI from the `env:` block. The same code, no special case for CI.
- **No call to the NBP API in CI.** The FX rates are committed in `data/reference/fx_rates.csv`. A test run must not fail because another website is slow or down.
- **Reproducibility check.** After the pipeline, `git diff --exit-code docs/recon_evaluation.md` fails the job if the freshly generated report differs from the committed one. Seed 42 gives the same data on Windows with Python 3.13 and on Linux with Python 3.12, and CI proves it on every push.
- **Python 3.12 and pinned package versions.** `requirements.txt` has exact versions, `npm ci` installs exactly `package-lock.json`. The same input gives the same result next month.
- **Two workflows, two jobs.** Testing runs on every branch; deploying only on `main`. A broken branch can never reach the public site.
- **Minimal permissions.** The deploy workflow asks only for `pages: write` and `id-token: write`; everything else is read-only.
- **`concurrency: pages`.** Two quick pushes do not deploy over each other; the older run is cancelled.
- **The published app uses the committed Parquet files.** The deploy does not need a database. Data changes are deliberate: run the pipeline, look at the result, commit the new export.

**Key code**

```yaml
services:
  postgres:
    image: postgres:16
    ports:
      - 5432:5432
    options: >-
      --health-cmd "pg_isready -U kestrel -d kestrel"
      --health-interval 5s --health-retries 10
```

A service container lives as long as the job. `ports` makes it reachable as `localhost:5432` from the steps.

```yaml
- name: Check that the result is reproducible
  run: git diff --exit-code docs/recon_evaluation.md
```

`git diff --exit-code` returns 1 when the file changed, and any step that returns a non-zero code fails the job.

```yaml
- uses: actions/upload-pages-artifact@v3
  with:
    path: app/dist
```

The build job packs `app/dist`; the deploy job (`actions/deploy-pages`) publishes that package.

**How it was checked**

- `pipeline.yml` ran green on GitHub for the branch: pipeline, reproducibility check, 120 tests, app build (about 2 minutes).
- `deploy-app.yml` ran green after Pages was switched to "GitHub Actions". The published site was opened in a browser: all five screens load, a query runs in the SQL playground, and a reload on `#/reconciliation` works.
- Lesson: the first deploy failed with "404, ensure GitHub Pages has been enabled". The workflow cannot enable Pages itself; the repository setting must exist first.

### Türkçe

**Ne yaptık**

- `.github/workflows/pipeline.yml`: her push'ta tüm pipeline'ı PostgreSQL 16 üzerinde çalıştırır, sonucun reproducible olduğunu kontrol eder, testleri çalıştırır ve React uygulamasını build eder.
- `.github/workflows/deploy-app.yml`: `main`'e her push'ta uygulamayı build eder ve GitHub Pages'e yayınlar.

GitHub'da bir kerelik ayar: Settings → Pages → Source: **GitHub Actions**.

**Neden böyle tasarladık**

- **CI, "temiz bir makinede çalışıyor" iddiasını kanıtlar.** Runner sıfırdan başlar: `.venv` yok, veritabanı yok, üretilmiş veri yok. Pipeline orada geçiyorsa repoyu clone eden herkes çalıştırabilir.
- **Mock değil, gerçek PostgreSQL.** `services: postgres`, `docker-compose.yml` ile aynı `postgres:16` image'ını başlatır. Ürün SQL'in kendisi olduğu için gerçek veritabanında çalışmalıdır.
- **Health check önemlidir.** Başlamış bir container henüz bağlantı kabul eden bir veritabanı değildir. `--health-cmd pg_isready`, job'ı veritabanı hazır olana kadar bekletir.
- **Bağlantı ayarları environment variable'lardan gelir.** `pipeline/db.py`, `PGHOST`, `PGUSER`, … okur. Lokalde `.env`'den, CI'da `env:` bloğundan gelir. Aynı kod; CI için özel durum yok.
- **CI'da NBP API çağrısı yok.** FX kurları `data/reference/fx_rates.csv` olarak commit edilmiştir. Bir test, başka bir site yavaş diye fail etmemelidir.
- **Reproducibility kontrolü.** Pipeline'dan sonra `git diff --exit-code docs/recon_evaluation.md`, yeni üretilen rapor commit edilmiş olandan farklıysa job'ı fail eder. Seed 42, Windows + Python 3.13'te ve Linux + Python 3.12'de aynı veriyi üretir; CI bunu her push'ta kanıtlar.
- **Python 3.12 ve sabit paket sürümleri.** `requirements.txt` tam sürümleri içerir, `npm ci` tam olarak `package-lock.json`'ı kurar. Aynı girdi gelecek ay da aynı sonucu verir.
- **İki workflow, iki job.** Test her branch'te, deploy sadece `main`'de çalışır. Bozuk bir branch yayındaki siteye ulaşamaz.
- **Minimum permission.** Deploy workflow'u sadece `pages: write` ve `id-token: write` ister; gerisi read-only.
- **`concurrency: pages`.** Arka arkaya iki push birbirinin üzerine deploy etmez; eski run iptal edilir.
- **Yayındaki uygulama commit edilmiş Parquet dosyalarını kullanır.** Deploy için veritabanı gerekmez. Veri değişikliği bilinçli yapılır: pipeline'ı çalıştır, sonuca bak, yeni export'u commit et.

**Nasıl kontrol edildi**

- `pipeline.yml` GitHub'da branch için yeşil çalıştı: pipeline, reproducibility kontrolü, 120 test, app build (yaklaşık 2 dakika).
- `deploy-app.yml`, Pages ayarı "GitHub Actions" yapıldıktan sonra yeşil çalıştı. Yayındaki site tarayıcıda açıldı: beş ekran yükleniyor, SQL playground'da query çalışıyor, `#/reconciliation` üzerinde sayfa yenileme çalışıyor.
- Ders: ilk deploy "404, ensure GitHub Pages has been enabled" hatasıyla fail etti. Workflow Pages'i kendisi açamaz; önce repo ayarı yapılmalıdır.

### Glossary (EN → TR)

| English | Türkçe |
|---|---|
| continuous integration (CI) | sürekli entegrasyon (her push'ta otomatik build ve test) |
| workflow | iş akışı (bir `.yml` dosyası) |
| job / step | iş / adım |
| runner | workflow'u çalıştıran geçici makine |
| service container | job'ın yanında çalışan yardımcı container |
| health check | sağlık kontrolü (servis hazır mı?) |
| artifact | bir job'ın ürettiği dosya paketi |
| exit code | çıkış kodu (0 = başarılı) |
| reproducible | tekrarlanabilir (aynı girdi → aynı çıktı) |
| lockfile | kurulacak tam sürümleri sabitleyen dosya |
| deploy | yayına almak |

### Interview questions

**Q: What does your CI pipeline do?**
A: On every push it starts PostgreSQL 16 as a service container, installs the pinned Python packages, runs the whole pipeline from data generation to export, checks that the evaluation report is identical to the committed one, runs 120 tests, and builds the web app. A second workflow deploys the app to GitHub Pages from `main`.

**Q: Why run against a real database in CI?**
A: Most of the project is SQL: window functions, `LATERAL`, `FULL OUTER JOIN`, `COPY`. A mock or SQLite would not run the same statements. A service container gives the real engine in a few seconds.

**Q: How do you know the pipeline is deterministic?**
A: Every random step uses seed 42, every export has a fixed `ORDER BY`, and package versions are pinned. CI regenerates everything on a different OS and Python version and compares the evaluation report with `git diff --exit-code`.

**Q: How does the same code connect to the database locally and in CI?**
A: Through environment variables. Locally `python-dotenv` loads them from `.env`; in CI the workflow sets them in `env:`. The code only calls `os.getenv`.

**Q: Why does CI not call the NBP API?**
A: Tests should fail only when my code is wrong. The rates are fetched once by a separate script and committed as reference data, so CI has no external dependency.

**Q: What is the difference between `npm install` and `npm ci`?**
A: `npm ci` installs exactly what `package-lock.json` says and fails if it does not match `package.json`. It never changes the lockfile, so CI builds are repeatable.

---

## Step 14 — Documentation

### English

**What we built**

- `README.md`: pitch, live demo link, GIF, three headline numbers, then business problem → architecture → data model → reconciliation logic → results → how to run → structure → limits → next steps.
- `docs/architecture.md`: data flow and star schema as Mermaid diagrams, a table of the layers, the pipeline steps.
- `pipeline/data_dictionary.py` and `python -m pipeline.run docs`: writes `docs/data_dictionary.md` (33 tables, every column) from the comments stored in PostgreSQL. It is the last step of `all`.
- `docs/img/demo.gif`: eight frames of the live app (0.5 MB).
- `tests/test_docs.py`: 3 tests. CI now also fails when the committed data dictionary differs from a freshly generated one.

**Why this design**

- **A README is read in 30 seconds.** The first screen answers: what is it, can I click it, does it work, how good is it. Details come after, in the order a reviewer asks: why → how → results → how to run.
- **Three numbers at the top.** 91.6% explained, precision/recall 1.00, 35 checks. A number is remembered; "a robust reconciliation framework" is not.
- **Honest about the perfect score.** Precision and recall of 1.00 on synthetic data proves that the rules and the evaluation work, not that real data would be this clean. The README says so directly. An interviewer trusts the other numbers more after reading that.
- **A "Known limits" section.** Every project has limits. Writing them down shows they are known decisions, not accidents.
- **Diagrams as Mermaid text.** GitHub renders Mermaid inside Markdown. The diagram is text in git: it shows up in a diff and needs no drawing tool.
- **The data dictionary is generated, not written.** The descriptions live in one place: `COMMENT ON` in the SQL files, next to the column they describe. PostgreSQL stores them in its catalog, and a small script reads them back. Hand-written documentation goes out of date; this one cannot, because CI compares it with the database on every push.
- **The catalog, not `information_schema`.** Comments are only available through `obj_description()` and `col_description()`, which need the table's `oid` from `pg_class`.
- **The GIF is made by a script** (Playwright screenshots, then Pillow). It can be repeated after any change of the app.

**Key code**

```sql
SELECT a.attname,
       format_type(a.atttypid, a.atttypmod)  AS data_type,
       col_description(a.attrelid, a.attnum) AS column_comment
FROM pg_attribute a
WHERE a.attrelid = (%s || '.' || %s)::regclass
  AND a.attnum > 0
  AND NOT a.attisdropped
ORDER BY a.attnum
```

- `pg_attribute` has one row per column of every table.
- `'dwh.dim_loan'::regclass` turns a table name into its internal id (`oid`).
- `format_type` gives the type as you would write it: `numeric(18,2)`, not just `numeric`.
- `attnum > 0` skips hidden system columns; `attisdropped` skips columns that were deleted.

```yaml
run: git diff --exit-code docs/recon_evaluation.md docs/data_dictionary.md
```

If someone changes a `COMMENT ON` and forgets to regenerate the dictionary, CI is red.

**How it was checked**

- `python -m pipeline.run all` writes the dictionary; no table and no column has an empty description.
- 123 tests pass.
- All four Mermaid diagrams were rendered with the Mermaid library (no syntax errors), and every relative link in the README points to an existing file.

### Türkçe

**Ne yaptık**

- `README.md`: tek cümlelik tanıtım, canlı demo linki, GIF, üç ana sayı; sonra iş problemi → mimari → veri modeli → reconciliation mantığı → sonuçlar → nasıl çalıştırılır → klasör yapısı → sınırlar → sonraki adımlar.
- `docs/architecture.md`: Mermaid ile veri akışı ve star schema diyagramları, katman tablosu, pipeline adımları.
- `pipeline/data_dictionary.py` ve `python -m pipeline.run docs`: `docs/data_dictionary.md` dosyasını (33 tablo, tüm kolonlar) PostgreSQL'de saklanan comment'lerden üretir. `all` komutunun son adımıdır.
- `docs/img/demo.gif`: canlı uygulamadan sekiz kare (0,5 MB).
- `tests/test_docs.py`: 3 test. CI artık commit edilmiş data dictionary yeni üretilenden farklıysa da fail eder.

**Neden böyle tasarladık**

- **README 30 saniyede okunur.** İlk ekran şu sorulara cevap verir: bu nedir, tıklayabilir miyim, çalışıyor mu, ne kadar iyi. Detaylar sonra gelir; sıra, inceleyen kişinin soracağı sıradır: neden → nasıl → sonuçlar → nasıl çalıştırılır.
- **En üstte üç sayı.** %91,6 explained, precision/recall 1,00, 35 check. Sayı akılda kalır; "sağlam bir reconciliation framework'ü" kalmaz.
- **Mükemmel skor konusunda dürüstlük.** Sentetik veride 1,00 precision ve recall, kuralların ve değerlendirmenin çalıştığını kanıtlar; gerçek verinin bu kadar temiz olacağını değil. README bunu açıkça söyler. Bunu okuyan bir mülakatçı diğer sayılara daha çok güvenir.
- **"Known limits" bölümü.** Her projenin sınırı vardır. Yazmak, bunların kaza değil bilinçli karar olduğunu gösterir.
- **Diyagramlar Mermaid metni.** GitHub, Markdown içindeki Mermaid'i çizer. Diyagram git'te metindir: diff'te görünür, çizim aracı gerekmez.
- **Data dictionary elle yazılmaz, üretilir.** Açıklamalar tek yerde durur: SQL dosyalarındaki `COMMENT ON`, anlattığı kolonun hemen yanında. PostgreSQL bunları catalog'unda saklar, küçük bir script geri okur. Elle yazılan dokümantasyon eskir; bu eskiyemez, çünkü CI her push'ta veritabanıyla karşılaştırır.
- **`information_schema` değil, catalog.** Comment'lere sadece `obj_description()` ve `col_description()` ile ulaşılır; bunlar tablonun `pg_class`'taki `oid` değerini ister.
- **GIF bir script ile üretilir** (Playwright ekran görüntüleri, sonra Pillow). Uygulama değişince tekrar üretilebilir.

**Nasıl kontrol edildi**

- `python -m pipeline.run all` dictionary'yi yazar; açıklaması boş tablo veya kolon yok.
- 123 test geçiyor.
- Dört Mermaid diyagramı Mermaid kütüphanesiyle render edildi (syntax hatası yok); README'deki tüm relative linkler var olan dosyalara gidiyor.

### Glossary (EN → TR)

| English | Türkçe |
|---|---|
| data dictionary | veri sözlüğü (tablo ve kolon açıklamaları) |
| system catalog | PostgreSQL'in kendi tabloları hakkındaki bilgiyi tuttuğu tablolar |
| oid | PostgreSQL'de bir nesnenin iç kimlik numarası |
| headline number | öne çıkan ana sayı |
| pitch | kısa tanıtım cümlesi |
| badge | rozet (README'deki CI durumu görseli) |
| documentation drift | dokümantasyonun koddan uzaklaşması, eskimesi |
| single source of truth | tek doğru kaynak |
| known limits | bilinen sınırlar |

### Interview questions

**Q: How do you keep documentation in sync with the database?**
A: I do not write it twice. Every table and column has a `COMMENT ON` in the SQL file. A script reads the comments from the PostgreSQL catalog and writes the Markdown data dictionary. CI regenerates it and fails if it differs from the committed file.

**Q: Where does PostgreSQL store comments, and how do you read them?**
A: In the system catalog (`pg_description`). I read them with `obj_description(table_oid)` for tables and `col_description(table_oid, column_number)` for columns, joined to `pg_class` and `pg_attribute`.

**Q: Your precision and recall are 1.00. Is that realistic?**
A: No, and the README says so. The breaks are synthetic and each has a clean signature, and the rules were written for exactly these types. The value of the result is the method: a ground truth that the pipeline never sees, precision and recall per break type, and the explained share measured on the gross gap. On real data I would expect overlapping breaks and lower numbers, and the same evaluation would show where.

**Q: Why do you report the gross gap and not the net gap?**
A: In the net gap a missing posting of −5 million and a duplicate of +5 million cancel to zero, although both are errors. The gross gap adds absolute differences, so it measures the work that has to be explained: 194 million PLN gross against 8.8 million net.

**Q: What would you change for production?**
A: Incremental loads instead of a full reload, slowly changing dimensions, an orchestrator with retries and alerts, several break types per loan-month, tolerances per currency, and access control on the schemas.

---

## Step 15 — Power BI guide

### English

**What we built**

`powerbi/README.md`: a build guide for the Power BI report. The report itself is built by hand in Power BI Desktop; the repository holds the data (`powerbi/data/*.csv`) and the instructions.

1. Which CSV files to load and which column types to set.
2. The relationships of the star schema.
3. All DAX measures, ready to copy.
4. Three pages: Portfolio, Reconciliation, Data quality.
5. Control numbers to verify the report.

**Why this design**

- **The same star schema, a second tool.** The fact and dimension tables go into Power BI unchanged. That is the purpose of a star schema: any BI tool understands "filters flow from dimensions to facts".
- **Measures, not the pre-aggregated marts, for the portfolio.** `portfolio_monthly` is ideal for a web chart, but Power BI users slice by anything (city, cohort, currency). A measure on the fact answers every combination; a mart answers only the ones it was built for.
- **The reconciliation marts are used as they are.** Break classification is business logic and lives in SQL. Rebuilding it in DAX would mean two definitions that can disagree.
- **A balance is semi-additive.** You can add balances across loans or products, but not across months: January + February is not a balance. `Portfolio Balance` therefore takes only the last month-end in the current filter. A plain `SUM` shows 26.7 billion instead of 1.18 billion when no month is selected.
- **Ratios are divided sums.** `NPL Ratio = DIVIDE([NPL Balance], [Portfolio Balance])` and `Explained % = DIVIDE(SUM(explained), SUM(gross))`. An average of monthly percentages would give every month the same weight.
- **Date table.** `DATEADD` and other time-intelligence functions need a table with one row for every day, marked as the date table. `dim_date` is exactly that.
- **Reconciliation marts are related to `dim_date` by `month_end`.** One month slicer filters the whole report.
- **Control numbers.** Every expected value was calculated from the CSV files. A report that matches them was built correctly; a table of typical mistakes shows what each wrong number means.
- **The locale trap is documented.** On a Polish or Turkish Windows a dot-decimal CSV is the most common reason for wrong amounts.

**Key code**

```dax
Portfolio Balance =
VAR LastSnapshot = MAX ( fact_loan_balance[date_sk] )
RETURN
    CALCULATE (
        SUM ( fact_loan_balance[outstanding_pln] ),
        fact_loan_balance[date_sk] = LastSnapshot
    )
```

- `VAR` stores a value once: the largest `date_sk` visible in the current filter (the selected month, year, or everything).
- `CALCULATE` evaluates the `SUM` again with one more filter: only that snapshot.

```dax
Balance Previous Month =
CALCULATE ( [Portfolio Balance], DATEADD ( dim_date[full_date], -1, MONTH ) )
```

`DATEADD` moves the dates of the current filter one month back; the measure is then calculated for those dates.

**How it was checked**

- Every control number in the guide was calculated from the CSV files with pandas.
- The DAX could not be run here (Power BI Desktop is Windows only). The first build of the report is the test: the numbers must match section 5 of the guide.

### Türkçe

**Ne yaptık**

`powerbi/README.md`: Power BI raporu için kurulum rehberi. Raporun kendisi Power BI Desktop'ta elle kurulur; repoda veri (`powerbi/data/*.csv`) ve talimatlar bulunur.

1. Hangi CSV dosyaları yüklenecek, hangi kolon tipi verilecek.
2. Star schema ilişkileri.
3. Kopyalanmaya hazır tüm DAX measure'ları.
4. Üç sayfa: Portfolio, Reconciliation, Data quality.
5. Raporu doğrulamak için kontrol sayıları.

**Neden böyle tasarladık**

- **Aynı star schema, ikinci bir araç.** Fact ve dimension tabloları Power BI'a değişmeden girer. Star schema'nın amacı budur: her BI aracı "filtre dimension'dan fact'e akar" mantığını anlar.
- **Portföy için hazır mart değil, measure.** `portfolio_monthly` bir web grafiği için idealdir, ama Power BI kullanıcısı her şeye göre keser (şehir, cohort, para birimi). Fact üzerindeki measure her kombinasyona cevap verir; mart sadece tasarlandığı kombinasyonlara.
- **Reconciliation mart'ları olduğu gibi kullanılır.** Break sınıflandırması iş mantığıdır ve SQL'de durur. DAX'ta yeniden yazmak, birbirinden farklı sonuç verebilecek iki tanım demektir.
- **Bakiye semi-additive'dir.** Bakiyeler krediler veya ürünler arasında toplanabilir, aylar arasında toplanamaz: Ocak + Şubat bir bakiye değildir. Bu yüzden `Portfolio Balance` sadece filtredeki son month-end'i alır. Düz bir `SUM`, ay seçili değilken 1,18 milyar yerine 26,7 milyar gösterir.
- **Oranlar toplamların bölümüdür.** `NPL Ratio = DIVIDE([NPL Balance], [Portfolio Balance])` ve `Explained % = DIVIDE(SUM(explained), SUM(gross))`. Aylık yüzdelerin ortalaması her aya aynı ağırlığı verirdi.
- **Date table.** `DATEADD` gibi time-intelligence fonksiyonları, her gün için bir satırı olan ve date table olarak işaretlenmiş bir tablo ister. `dim_date` tam olarak budur.
- **Reconciliation mart'ları `month_end` üzerinden `dim_date`'e bağlanır.** Tek bir ay slicer'ı tüm raporu filtreler.
- **Kontrol sayıları.** Beklenen her değer CSV dosyalarından hesaplandı. Bu sayıları veren rapor doğru kurulmuştur; tipik hatalar tablosu her yanlış sayının ne anlama geldiğini gösterir.
- **Locale tuzağı yazıldı.** Lehçe veya Türkçe Windows'ta, ondalık ayracı nokta olan CSV yanlış tutarların en sık sebebidir.

**Nasıl kontrol edildi**

- Rehberdeki her kontrol sayısı CSV dosyalarından pandas ile hesaplandı.
- DAX burada çalıştırılamadı (Power BI Desktop sadece Windows'ta çalışır). Raporun ilk kurulumu testin kendisidir: sayılar rehberin 5. bölümüyle tutmalıdır.

### Glossary (EN → TR)

| English | Türkçe |
|---|---|
| measure | measure (filtreye göre anlık hesaplanan DAX formülü) |
| calculated column | hesaplanmış kolon (satır satır, yüklemede hesaplanır) |
| filter context | filtre bağlamı (o anda geçerli slicer ve satır filtreleri) |
| semi-additive | yarı toplanabilir (bazı boyutlarda toplanır, zamanda toplanmaz) |
| snapshot | belirli bir andaki durum (month-end bakiyesi) |
| relationship (many-to-one) | ilişki (çoktan bire) |
| cross-filter direction | filtre yönü |
| slicer | rapor üzerindeki filtre kutusu |
| time intelligence | zaman bazlı DAX fonksiyonları (`DATEADD` vb.) |
| locale | bölgesel ayar (ondalık ayracı, tarih formatı) |

### Interview questions

**Q: What is the difference between a measure and a calculated column?**
A: A calculated column is computed once per row when the data is loaded and stored in the model. A measure is computed at query time for the current filter context. Ratios and totals must be measures, because their value depends on what the user selected.

**Q: Why can you not simply SUM the balance?**
A: A balance is a snapshot, so it is semi-additive: it adds up across loans, not across time. My measure finds the last month-end in the filter context and sums only that. Summing all 24 month-ends would show 26.7 billion instead of 1.18 billion.

**Q: Why DIVIDE instead of the "/" operator?**
A: `DIVIDE` returns blank (or a value you choose) when the denominator is zero, where `/` returns an error or infinity that breaks a visual.

**Q: Why is a star schema recommended for Power BI?**
A: Filters travel from the one side to the many side of a relationship. With dimensions around a fact, every slicer has one clear path, measures stay simple, and the engine compresses the narrow fact table well. A single wide table repeats attributes, and a snowflake or many-to-many model makes filter paths ambiguous.

**Q: Why did you not rebuild the break classification in DAX?**
A: A rule should have one definition. The classification is in SQL, tested and evaluated there. Power BI reads the result. If I copied the rules into DAX, the two versions could drift apart and the report would no longer match the warehouse.

**Q: How do you test a Power BI report?**
A: With control totals from the source. I calculated the expected values of each measure from the exported files for one month and for all months, and listed them in the guide. If the report matches, types, relationships and measures are right.

---

## After step 15 — UI redesign

### English

The first version of the app was navy and white (described in Step 12). It got a new look that is also clearly different from the second Kestrel Bank project (the collateral valuation app, which is green on warm paper with a side menu), so the two demos cannot be mixed up. No query, table or number changed; only `app/src/styles.css` and the labels in the top bar of `app/src/App.jsx`.

- **Layout:** a dark slate top bar with the menu and the month-end selector; the active page has a line under it. On a phone the menu gets its own row and scrolls sideways.
- **Cards:** white cards on a cool grey page. KPI tiles have a burgundy bar on the left edge. Table headers sit on a light grey band.
- **Colour:** one accent, burgundy `#8c2f45` (buttons, links, selected row).
  - Products are burgundy / teal / amber (Mortgage / Consumer / SME loan).
  - The sign of a difference is teal (GL above Core) and burgundy (GL below Core).
  - Status colours are unchanged and still come with an icon and a word.
- **Checked, not guessed:** the three product colours and the teal/burgundy pair were run through a colour-blindness check before use. The first teal was too grey and failed; a slightly stronger one passed.
- **SQL editor:** dark, like a code editor, so it is obvious where to type.
- **Light theme only.** The old dark-mode block was removed: one theme that is tuned well is better than two that are half tuned. This replaces the "dark mode" notes in Step 12.
- **Why it was cheap:** every colour was already a CSS variable and the pages only use the variable names, so the page files did not need to change.

### Türkçe

Uygulamanın ilk sürümü lacivert-beyazdı (Step 12). Yeni görünüm, ikinci Kestrel Bank projesinden (sıcak kâğıt zeminli, yeşil, yan menülü teminat değerleme uygulaması) de bilerek farklı; iki demo birbirine karışmaz. Hiçbir sorgu, tablo ya da sayı değişmedi; sadece `app/src/styles.css` ve `app/src/App.jsx` içindeki üst çubuk.

- **Yerleşim:** menü ve month-end seçicisi koyu bir üst çubukta; aktif sayfanın altında çizgi var. Telefonda menü kendi satırına iner ve yana kayar.
- **Kartlar:** soğuk gri zemin üzerinde beyaz kartlar. KPI kutularının sol kenarında bordo bir şerit var. Tablo başlıkları açık gri bir bant üzerinde.
- **Renk:** tek vurgu rengi, bordo `#8c2f45` (butonlar, linkler, seçili satır).
  - Ürünler bordo / teal / kehribar (Mortgage / Consumer / SME loan).
  - Farkın işareti teal (GL, Core'un üstünde) ve bordo (GL, Core'un altında).
  - Status renkleri aynı; yine ikon ve kelimeyle birlikte geliyor.
- **Tahmin değil, kontrol:** üç ürün rengi ve teal/bordo çifti kullanılmadan önce renk körlüğü kontrolünden geçirildi. İlk teal fazla griydi ve kaldı; biraz daha canlısı geçti.
- **SQL editörü:** kod editörü gibi koyu; nereye yazılacağı belli.
- **Sadece light tema.** Eski dark mode bloğu kaldırıldı: iyi ayarlanmış tek tema, yarım ayarlanmış iki temadan iyidir. Step 12'deki "dark mode" notlarının yerine bu geçerli.
- **Neden ucuz oldu:** bütün renkler zaten CSS değişkeniydi ve sayfalar sadece değişken adlarını kullanıyordu; sayfa dosyalarını değiştirmek gerekmedi.
