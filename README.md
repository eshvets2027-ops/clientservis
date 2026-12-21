# Платформа оголошень (Marketplace API) — Kramnytsia

Простий та охайний навчальний проєкт платформи оголошень у стилі Rozetka на **Python (Django + Django REST Framework)**, **HTML**, **CSS** та **JSON**.
Реалізовано відповідно до вимог **Етапів 1–7** (варіант 3.3).

---

## 1. Запуск проєкту «з нуля»

```bash
cd django_marketplace
python -m venv .venv

# Активація (Windows / Linux або macOS)
.venv\Scripts\activate
# source .venv/bin/activate

pip install -r requirements.txt
cp .env.example .env

python manage.py migrate
python manage.py seed_marketplace
python manage.py runserver
```

### Корисні адреси після запуску
- Маркетплейс (HTML + CSS): `http://127.0.0.1:8000/`
- Перевірка стану сервісу: `http://127.0.0.1:8000/health`
- Swagger UI (документація API, відкривається окремо): `http://127.0.0.1:8000/api/docs/`
- OpenAPI JSON-схема: `http://127.0.0.1:8000/api/schema/`

### Демо-акаунти (після `seed_marketplace`)
Параметри акаунтів задаються у `.env` через змінні `DEMO_ADMIN_*`, `DEMO_SELLER_*` і `DEMO_BUYER_*`.
Паролі не містяться в репозиторії або seed-файлі. Для демо-захисту обов’язково заповніть усі три змінні пароля перед `seed_marketplace`.

### Тести та лінтер
```bash
pytest
ruff check .
```

---

## 2. Змінні оточення (`.env`)

Усі секрети зберігаються поза кодом у файлі `.env` (шаблон `.env.example`):

| Змінна | Призначення |
|---|---|
| `DJANGO_ENV` | `development` або `production` |
| `DJANGO_DEBUG` | `True` для розробки, `False` для продакшену |
| `DJANGO_SECRET_KEY` | Секретний ключ Django |
| `DATABASE_URL` | `sqlite:///db.sqlite3` або рядок підключення PostgreSQL |
| `JWT_SECRET_KEY` | Ключ підпису JWT (`HS256`) |
| `CORS_ALLOWED_ORIGINS` | Дозволені домени клієнта |
| `GEOCODING_API_URL` | Зовнішній сервіс геокодування (Nominatim) |
| `MODERATION_API_URL`, `MODERATION_API_KEY` | Зовнішній сервіс ШІ-модерації (опціонально) |
| `OAUTH_CLIENT_ID`, `OAUTH_CLIENT_SECRET` | Дані Google OAuth 2.0 |
| `DEMO_ADMIN_EMAIL`, `DEMO_ADMIN_PASSWORD` | Демо-обліковий запис адміністратора |
| `DEMO_SELLER_EMAIL`, `DEMO_SELLER_PASSWORD` | Демо-продавець |
| `DEMO_BUYER_EMAIL`, `DEMO_BUYER_PASSWORD` | Демо-покупець |
| `MAX_UPLOAD_IMAGE_MB` | Максимальний розмір фото товару в МБ (за замовчуванням 5) |

---

## 3. Структура файлів

```text
django_marketplace/
├── manage.py
├── pyproject.toml
├── requirements.txt
├── .env.example
├── README.md
├── marketplace_project/
│   ├── settings.py               # Конфігурація з .env, JWT, CORS, Security, OpenAPI
│   └── urls.py                   # /health, /api/docs/, маршрути застосунку
└── marketplace/
    ├── models.py                 # 7 сутностей + складений індекс
    ├── migrations/
    │   ├── 0001_initial.py
    │   └── 0002_add_listing_search_index.py
    ├── repositories.py           # Шар доступу до даних (select_related, Count)
    ├── services.py               # Бізнес-логіка, JWT/OAuth, кеш, фон, файли
    ├── serializers.py            # Валідація та захист від mass assignment
    ├── exceptions.py             # Помилки у форматі RFC 7807
    ├── authentication.py         # Перевірка Bearer JWT
    ├── permissions.py            # RBAC (401 та 403)
    ├── api_views.py              # REST API контролери
    ├── web_views.py              # HTML-контролери
    ├── tests.py                  # Інтеграційні тести
    ├── data/seed_data.json       # Початкові дані в JSON
    ├── templates/marketplace/    # HTML-шаблони у стилі Rozetka
    └── static/marketplace/css/   # Чистий CSS
```

---

## 4. ER-діаграма бази даних (Етап 1)

```mermaid
erDiagram
    USER ||--o{ LISTING : "публікує (1:N)"
    CATEGORY ||--o{ LISTING : "містить (1:N)"
    USER ||--o{ FAVORITE : "обране"
    LISTING ||--o{ FAVORITE : "у списку"
    LISTING ||--o{ MESSAGE : "листування (1:N)"
    USER ||--o{ REFRESH_TOKEN : "сесії JWT"
    LISTING ||--o{ BACKGROUND_JOB : "фонова модерація"
```

---

## 5. Поетапний опис реалізації (Етапи 1–7)

### Етап 1. Ініціалізація проєкту та модель даних
- Побудовано тришарову архітектуру: **Контролер (`api_views.py`) → Сервіс (`services.py`) → Репозиторій (`repositories.py`) → Модель (`models.py`)**.
- Налаштовано `ruff`, `.gitignore`, `.env.example`, `README.md`, endpoint `GET /health` та міграцію `0001_initial.py`.

### Етап 2. CRUD, зв’язки 1:N, усунення N+1 та RFC 7807
- Реалізовано CRUD для категорій (`Category`) та оголошень (`Listing`), а також роботу з обраним (`Favorite`) і повідомленнями (`Message`).
- Проблему **N+1** усунено через `select_related("category", "seller")` у `ListingRepository` та `Count("listings")` у `CategoryRepository`.
- Додано фільтрацію (`category`, `q`, `city`, `min_price`, `max_price`), сортування (`price`, `-price`, `-created_at`) і пагінацію (`page`, `page_size` 1–100).
- Помилки повертаються у форматі **RFC 7807** (`application/problem+json`).
- Обране доступне сторінці `/favorites/` та через REST: `GET /api/favorites`, `POST /api/favorites` із `{ "listing_id": 1 }`, `DELETE /api/favorites/<listing_id>`. Усі операції потребують `Authorization: Bearer <access_token>`.
- Кабінет `/seller/` показує «Мої оголошення» поточного користувача. Адміністратор також бачить усі товари платформи.
- Власник оголошення може видалити власний товар. Адміністратор може видалити будь-який товар і зобов’язаний передати `reason` у тілі `DELETE /api/listings/<listing_id>`.

### Етап 3. OpenAPI, тестування та робота з файлами
- Налаштовано `drf-spectacular`: інтерактивний Swagger UI доступний окремо на `/api/docs/`.
- У `marketplace/tests.py` додано інтеграційні тести («запит → відповідь → перевірка БД») на тестовій базі даних.
- Завантаження фото (`POST /api/listings/<id>/image`) перевіряє MIME-тип, розширення (`.jpg`, `.png`, `.webp`) та розмір (до 5 МБ).
- Фото завантажуються окремо від даних товару: у кабінеті `/seller/` є поле вибору файла та кнопка «Додати/замінити фото» для кожного товару.
- Під час створення товару у формі `/seller/` можна одразу вибрати фото. Після створення оголошення фото завантажується окремим запитом `POST /api/listings/<id>/image`.

### Етап 4. Фонові задачі, зовнішній REST API та індексація
- Налаштування винесені в `.env` (режими `development` / `production`).
- Фонові задачі працюють через вбудовану чергу `queue.Queue` + `threading.Thread` без зовнішнього брокера: створення оголошення не блокується, а статус модерації перевіряється через `GET /api/jobs/<job_id>`.
- `GeocodingService` виконує запити до OpenStreetMap Nominatim із тайм-аутом 3 с та кешем (`60 хв` для знайдених міст, `10 хв` для порожніх).
- Міграція `0002_add_listing_search_index.py` додає складений індекс `idx_listing_status_cat_created`. Порівняння плану виконання `EXPLAIN QUERY PLAN` доступне через:
```bash
python manage.py benchmark_queries
```
*(До індексу: `SCAN mp_listings + USE TEMP B-TREE FOR ORDER BY`; після індексу: `SEARCH mp_listings USING INDEX idx_listing_status_cat_created`.)*

### Етап 5. JWT-автентифікація
- Реєстрація та вхід хешують паролі через **bcrypt**.
- Видається пара `access_token` (15 хв) + `refresh_token` (7 днів).
- Оновлення (`POST /api/auth/refresh`) виконує ротацію токена, а вихід (`POST /api/auth/logout`) відкликає токен у таблиці `mp_refresh_tokens`.

### Етап 6. Авторизація RBAC, CSRF та CORS
- Ролі `admin`, `seller`, `buyer` + перевірка належності ресурсу власнику. Чітке розмежування **401** і **403**.
- **CSRF**: REST API захищений stateless Bearer-токенами (cookies не використовуються, тому CSRF неможливий), а HTML-форми Django захищені стандартним `{% csrf_token %}`.
- Налаштовано білий список `CORS_ALLOWED_ORIGINS` та заголовки безпеки HTTPS/HSTS для продакшену.

### Етап 7. Зовнішня автентифікація OAuth 2.0, секрети та валідація
- Реалізовано Google **OAuth 2.0 Authorization Code Flow** (`/api/auth/oauth/google/login` та `/callback`) із перевіркою `state`.
- Усі секрети зберігаються в `.env`; ротація ключів виконується зміною `JWT_SECRET_KEY` у середовищі та відкликанням записів у `mp_refresh_tokens`.
- Діє обмеження розміру тіла запиту (6 МБ), білий список полів у серіалізаторах (захист від mass assignment) та приховування внутрішніх помилок при `DJANGO_DEBUG=False`.
