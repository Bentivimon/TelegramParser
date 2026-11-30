# TelegramParser test kit

Скрипт `run_tests.py` виконує контрольовані запуски зі списку колеги і складає результати в
`testkit/results/<дата>/summary.md` (готові таблиці) + сирі `.txt` / `.csv` файли поруч.
Нічого в системі не змінює. Залежностей немає (Python 3.9+, `urllib`, `docker exec psql`).

## Підготовка (один раз)

1. Закомітити поточні зміни (зараз робоче дерево "dirty", інакше commit hash не відображає код, що тестується).
2. `docker compose up -d --build`, переконатись, що таблиці в БД створені.
3. Запускати з кореня репозиторію. У PowerShell задати креденшіали, щоб не вводити щоразу:

```powershell
$env:APP_ID   = "<app_id>"
$env:APP_HASH = "<app_hash>"
```

4. Необов'язково: `pip install qrcode` (QR малюватиметься прямо в консолі). Без цього перший вхід можна
   зробити у web-UI на http://localhost:5002 (сесія спільна), скрипт далі просто побачить `authorized`.

## Порядок запусків

| # | Команда | Що дає |
|---|---|---|
| 0 | `python testkit/run_tests.py env` | OS, CPU, RAM, Docker, PostgreSQL, версії Python/FastAPI/Telethon, commit |
| 1 | `python testkit/run_tests.py auth` | таблиця `Scenario / QR required / Status / Time` (4 сценарії; потрібно один раз відсканувати QR) |
| 2 | `python testkit/run_tests.py collect --channel <name> --posts 50 --comments 100 --runs 2` | `Run / Received / New inserted / Already existing / DB total / Runtime`, дублікати, sha256 CSV |
| 2b | `python testkit/run_tests.py collect --channel <name> --posts 50 --comments 100 --runs 1 --label later` | 3-й запуск пізніше (нові коментарі) |
| 3 | `python testkit/run_tests.py completeness --channel <name>` | повнота полів, `SenderId=-1`, дублікати натурального ключа |
| 4/5 | `python testkit/run_tests.py provenance` | таблиця implemented / not implemented + SHA-256 експорту (двічі) |
| 5 | `python testkit/run_tests.py restart --channel <name>` | `DB persisted / Session restored / Collection after restart / Result` |
| 6 | `python testkit/run_tests.py perf --channel <name> --comments 100` | 10 / 50 / 100 / 250 постів, runtime, comments/sec, помилки, FloodWait |
| 7 | `python testkit/run_tests.py async --channel <name> --posts 10 --comments 20` | часова лінія: collection → statistics update → `/analyze` → analytics |

`<name>` вводити точно так, як у формі UI (без `@`, якщо в UI так). Усі команди мають `--help`.
Ключ API скрипт читає з `TelegramParser.ServerPy/app.py`, у самому kit секретів немає.

## Важливо перед запуском

* **Порт.** Скрипт ходить напряму на `:8030`. Через nginx (`:5002`) збір довший за 60 с завершиться `504`
  (стандартний `proxy_read_timeout`). Це теж результат, але для вимірів треба `:8030`.
* **Тривалість.** У коді є пауза 0.5 с на кожен пост і кожен коментар. Найгірший випадок: 50×100 ≈ 42 хв,
  250×100 ≈ 3.5 год (якщо всі пости мають по 100+ коментарів). `perf` показує оцінку і питає підтвердження.
* `auth` (сценарій "first") **переносить** `sessions/*.session` у `sessions/_backup_<час>/`, нічого не видаляє.
* `restart` виконує `docker compose down` **без `-v`** (том БД зберігається). Ніколи не додавайте `-v`.
* Не надсилайте нікому папку `sessions/`: це доступ до Telegram-акаунта.

## Відомі нюанси, які скрипт відобразить у результатах

* API повертає лише CSV без лічильників, тому `New inserted` / `Already existing` рахуються за різницею `COUNT(*)` у БД.
* INFO-логи воркера (`StatisticsUpdateWorker started`, `Data analysis POST ... succeeded`) не видно, бо для логера
  `telegram` не налаштовано логування. Часову лінію в сценарії 7 будують за SQL-логом (`echo=True`) і access-логами uvicorn.
* Сигнал у чергу статистики ставиться і в `get_comments_async`, і в ендпоїнті, тобто **двічі за один збір**.
  Скрипт покаже кількість викликів `update_sender_cross_country_statistics()` та `/analyze` у сценарії 7.
* Між запусками `provenance` хеші Excel-файлів зазвичай різні (у `docProps/core.xml` пишеться час створення).
  Скрипт показує, які саме частини архіву відрізняються.
