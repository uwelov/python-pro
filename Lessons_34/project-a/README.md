# bookstore_project — інтернет-магазин книг на Django

Навчальний, але «справжній» інтернет-магазин книг: каталог із пошуком і фільтрами, кошик у сесії,
замовлення з оплатою через Stripe, авторизація з групами й правами, адмінка, інтернаціоналізація
(українська + англійська), async JSON API, Docker-середовище з PostgreSQL, Redis,
Celery, Gunicorn і NGINX, а також набір автоматизованих тестів.

| Область | Що реалізовано |
|---|---|
| Каталог | `Category`/`Book`, пошук (кирилиця), фільтри, пагінація, CRUD з правами |
| Акаунти | власна `User`, реєстрація/логін, групи «Бібліотекарі»/«Клієнти» |
| Замовлення | `Order`/`OrderItem`, session-кошик, `transaction.atomic` + блокування рядків, Stripe Checkout, вебхук, лист |
| i18n | uk + en (`.po`/`.mo`), перемикач мови, множина |
| REST API | DRF: ViewSets + роутер, вкладені серіалізатори, JWT, фільтри, пагінація 20/стор., throttling, CORS, документація `/api/docs/` |
| Async | 5 `async def` views з async ORM, Gunicorn + ASGI workers |
| Інфраструктура | Docker Compose, PostgreSQL, Redis cache, Celery/Beat, NGINX/Gunicorn, Sentry (опційно), міграція SQLite → PostgreSQL |
| Якість | pytest-django, APIClient, factory-boy, mock, тести кешу та Celery, AI code review ([`AI_REVIEW.md`](AI_REVIEW.md)) |

**Швидкий старт:** `docker compose up --build` → http://localhost:8000/ через NGINX.
**CI/CD та cloud deploy:** [`DEPLOYMENT_CICD_RENDER.md`](DEPLOYMENT_CICD_RENDER.md). Попереднє завдання: [`DEPLOYMENT_CACHE_CELERY.md`](DEPLOYMENT_CACHE_CELERY.md).
**Тести:** `pip install -r requirements-dev.txt && pytest`.

## Структура

```
bookstore_project/
├─ config/                  # налаштування проєкту (settings, urls, wsgi/asgi)
│  ├─ settings/              # base.py / development.py / production.py
│  ├─ celery.py               # Celery app + autodiscovery
│  ├─ tasks.py                # очищення прострочених сесій
│  ├─ urls.py
│  ├─ health.py               # /health/ — перевірка БД і Redis (для healthcheck)
│  └─ middleware.py           # власний RequestLoggingMiddleware
├─ accounts/                 # застосунок автентифікації
│  ├─ models.py               # кастомна модель User (AbstractUser + phone_number)
│  ├─ forms.py                 # RegisterForm, LoginForm (Bootstrap-віджети)
│  ├─ views.py                  # RegisterView, LoginView, LogoutView
│  ├─ urls.py                    # app_name="accounts"
│  ├─ admin.py
│  ├─ templates/accounts/         # login.html, register.html
│  └─ management/commands/
│     └─ setup_groups.py           # створює групи "Бібліотекарі"/"Клієнти"
├─ orders/                  # кошик, замовлення, оплата Stripe
│  ├─ models.py               # Order, OrderItem
│  ├─ cart.py                  # Cart (session): add / remove / clear
│  ├─ services.py              # create_order (transaction.atomic), cancel_order, mark_order_paid
│  ├─ payments.py              # Stripe Checkout Session, перевірка підпису вебхука
│  ├─ emails.py                # лист «замовлення прийнято»
│  ├─ tasks.py                 # Celery: email, cancel_stale_orders
│  ├─ views.py, urls.py        # кошик, checkout, success, вебхук (app_name="orders")
│  ├─ admin.py                 # Order + inline OrderItem
│  ├─ templates/orders/        # кошик, checkout, мої замовлення, шаблони листів
│  ├─ management/commands/cancel_stale_orders.py  # знімає резерв з «завислих» неоплачених замовлень
│  └─ tests.py                 # 53 тести (Django TestCase)
├─ locale/                  # переклади: uk/ та en/ (django.po + скомпільований django.mo)
│  └─ fill_translations.py   # заповнює англійські переклади в .po (див. розділ i18n)
├─ api/                     # REST API (DRF): views.py (ViewSets), serializers.py, permissions.py, filters.py, pagination.py, exceptions.py, urls.py
├─ tests/                   # pytest-тести: api/, unit/, integration/, ai_generated/, async, i18n; factories.py, conftest.py
├─ reports/                 # звіти покриття (txt, xml, html) — див. розділ «Звіти покриття»
├─ AI_REVIEW.md, AI_PROMPTS.md  # AI code review, генерація тестів, використані промпти
├─ pytest.ini, .coveragerc, requirements-dev.txt
├─ catalog/                 # застосунок з моделями, views, формами, шаблонами
│  ├─ async_views.py          # 5 async JSON API + view cache
│  ├─ cache.py, signals.py    # кеш деталей книг + invalidation через сигнали
│  ├─ tasks.py                # CSV-звіт за каталогом
│  ├─ models.py               # Category, Book (+ created_by → User)
│  ├─ admin.py
│  ├─ apps.py                  # реєстрація unicode-сумісної LIKE для SQLite
│  ├─ forms.py                  # BookForm (ModelForm з Bootstrap-віджетами)
│  ├─ views.py                   # 5 CBV + перевірка прав (permissions)
│  ├─ urls.py                     # URLconf застосунку, app_name="catalog"
│  ├─ migrations/
│  ├─ static/catalog/css/         # app-level статика (catalog.css)
│  ├─ templates/catalog/          # base.html, navbar, картки книг, форми, пагінація
│  └─ management/commands/
│     ├─ seed_demo_data.py         # наповнює базу тестовими даними
│     └─ demo_orm_queries.py       # демонструє filter/annotate/Q-запити
├─ static/css/               # project-level статика (project.css)
├─ legacy/                   # сюди кладеться старий db.sqlite3 для переносу в PostgreSQL
├─ logs/                     # app.log, requests.log (створюються автоматично)
├─ Dockerfile
├─ docker-compose.yml        # web + db + redis + celery + celery-beat + nginx
├─ nginx/default.conf        # reverse proxy + serving /static/
├─ DEPLOYMENT_CACHE_CELERY.md # докладна інструкція до завдання
├─ docker-entrypoint.sh      # очікування БД, міграції, collectstatic, групи
├─ manage.py
└─ requirements.txt
```

## Моделі

**Category** (`catalog/models.py`)
- `name` — назва категорії (унікальна)
- `slug` — слаг для URL (унікальний)

**Book**
- `title`, `author` — назва та автор
- `price` — ціна (`DecimalField`)
- `description` — опис (необов'язковий)
- `stock` — кількість на складі
- `category` — `ForeignKey` на `Category` (`related_name="books"`)
- `created_at` — дата додавання (проставляється автоматично)
- властивість `in_stock` — чи є книга в наявності (`stock > 0`)

## Адмін-панель (`catalog/admin.py`)

- **CategoryAdmin**
  - інлайн `BookInline` — книги категорії редагуються прямо на її сторінці
  - `list_display` показує кількість книг у категорії (через `annotate`)
  - пошук за назвою/слагом, автозаповнення слага з назви (`prepopulated_fields`)
- **BookAdmin**
  - `list_filter`: за категорією та власним фільтром **"наявність на складі"**
    (`StockStatusFilter` — showcase `SimpleListFilter`)
  - `search_fields`: назва, автор, опис
  - `list_editable`: ціну й кількість можна редагувати прямо у списку
  - `autocomplete_fields` для категорії (працює завдяки `search_fields` у `CategoryAdmin`)

## ORM-запити (`catalog/management/commands/demo_orm_queries.py`)

Демонструє:
1. `filter()` з кількома умовами (`stock__gt`, `price__lt`)
2. `filter()` через зв'язок (`category__slug`)
3. `Q`-об'єкти з `|` (АБО) — пошук за назвою або автором
4. `Q`-об'єкти з `&` та `~` (І, НЕ) — комбінований фільтр
5. `annotate()` з `Count` і `Avg` — статистика по категоріях
6. `annotate()` з умовним `Count(..., filter=Q(...))` — категорії з відсутніми книгами

### Про SQLite та кирилицю

SQLite за замовчуванням регістронезалежний `LIKE` робить лише для
ASCII-символів, тому `icontains` з кирилицею (наприклад, `"мартін"`)
без додаткових налаштувань нічого не знаходив. У `catalog/apps.py`
зареєстровано власну реалізацію SQL-функції `LIKE` на основі
`re.IGNORECASE | re.UNICODE`, яка коректно працює з будь-яким алфавітом.
Для PostgreSQL/MySQL цей обхідний шлях не потрібен — вони й так
регістронезалежні для Unicode за замовчуванням (залежно від колації).

## Class-Based Views та URL (`catalog/views.py`, `catalog/urls.py`)

Усі URL підключені через `catalog/urls.py` з `app_name = "catalog"`
(namespace), тому в шаблонах і коді вони викликаються як
`{% url 'catalog:book-list' %}`, `reverse('catalog:book-detail', ...)` тощо.

| View | URL | name |
|---|---|---|
| `BookListView` | `/` | `catalog:book-list` |
| `BookDetailView` | `/books/<pk>/` | `catalog:book-detail` |
| `BookCreateView` | `/books/add/` | `catalog:book-create` |
| `BookUpdateView` | `/books/<pk>/edit/` | `catalog:book-update` |
| `BookDeleteView` | `/books/<pk>/delete/` | `catalog:book-delete` |
| `CategoryListView` | `/categories/` | `catalog:category-list` |

**BookListView** вміє одночасно:
- пошук за назвою/автором (`?q=...`, через `Q`-об'єкти)
- фільтр за категорією (`?category=<slug>`)
- фільтр за наявністю (`?stock=in_stock` / `out_of_stock`)
- пагінацію (`paginate_by = 6`), яка зберігає активні фільтри в
  посиланнях "Далі"/"Назад" (через `querystring` у контексті)

**BookCreateView** / **BookUpdateView** використовують спільний шаблон
`book_form.html` (обидва за замовчуванням рендерять `<model>_form.html`)
і спільну форму `BookForm`. Після збереження показується
flash-повідомлення (`django.contrib.messages`) і редирект на деталі книги
(`get_absolute_url`).

**BookDeleteView** показує сторінку підтвердження і після POST редиректить
на список книг.

## Шаблони та Bootstrap (`catalog/templates/catalog/`)

- `base.html` — спільний каркас: Bootstrap 5 (CDN), navbar з посиланнями
  на "Книги"/"Категорії"/"+ Додати книгу", блок для flash-повідомлень,
  footer. Підключає і app-level (`catalog/css/catalog.css`), і
  project-level (`css/project.css`) статику.
- `book_list.html` — форма фільтрів (GET) + сітка карток книг
  (Bootstrap `card`, `row-cols-*`) + `{% include "catalog/_pagination.html" %}`
- `_pagination.html` — перевикористовуваний партial пагінації
  (Bootstrap `pagination`), зберігає `?q=`, `?category=`, `?stock=` при
  переході між сторінками
- `book_detail.html` — хлібні крихти, картка з повною інформацією,
  кнопки "Редагувати"/"Видалити"
- `book_form.html` — єдина форма для створення й редагування (перевіряє
  `{% if object %}` для заголовка та кнопки "Скасувати")
- `book_confirm_delete.html` — підтвердження видалення
- `category_list.html` — список категорій з кількістю книг (`annotate`),
  кожна веде на відфільтрований список книг

## Статичні файли (`config/settings.py`)

- `STATIC_URL = '/static/'`
- `STATICFILES_DIRS = [BASE_DIR / 'static']` — project-level статика
  (напр. `static/css/project.css`), що не прив'язана до конкретного застосунку
- `STATIC_ROOT = BASE_DIR / 'staticfiles'` — куди `collectstatic` збере
  файли для продакшну
- app-level статика (`catalog/static/catalog/css/catalog.css`)
  підхоплюється автоматично завдяки `django.contrib.staticfiles` в
  `INSTALLED_APPS` — окремо нічого реєструвати не треба

## Авторизація (застосунок `accounts`)

### Custom User Model

`accounts.User` успадковує `AbstractUser` і додає поле `phone_number`.
`AUTH_USER_MODEL = 'accounts.User'` виставлено в `settings.py` **до**
першої міграції — підмінити модель користувача після того, як міграції
з FK на стандартний `auth.User` вже застосовані до бази, Django не
дозволяє.

Модель `Book` має `created_by` (`FK` на `settings.AUTH_USER_MODEL`,
`null=True, blank=True, on_delete=SET_NULL`) — показує, хто додав книгу,
і використовується для демонстрації зв'язку User ↔ бізнес-модель.

### Реєстрація / логін / логаут

| Що | URL | name |
|---|---|---|
| Реєстрація | `/accounts/register/` | `accounts:register` |
| Логін | `/accounts/login/` | `accounts:login` |
| Логаут | `/accounts/logout/` (лише POST) | `accounts:logout` |

- `RegisterView` — `CreateView` на основі `RegisterForm`
  (`UserCreationForm` + обов'язковий email і необов'язковий телефон),
  після успішної реєстрації одразу логінить користувача.
- `LoginView`/`LogoutView` — обгортки над стандартними
  `django.contrib.auth.views`, зі своїм шаблоном і Bootstrap-формою.
  Логаут приймає лише `POST` (вимога Django з 5.0+), тому в navbar це
  кнопка всередині `<form>`, а не звичайне посилання.
- `LOGIN_URL`, `LOGIN_REDIRECT_URL`, `LOGOUT_REDIRECT_URL` налаштовані
  в `settings.py`.

### Permissions та Groups

Команда `setup_groups` створює дві групи на основі стандартних
Django-прав моделі `Book`:

| Група | Права |
|---|---|
| **Бібліотекарі** | `add_book`, `change_book`, `delete_book`, `view_book` |
| **Клієнти** | `view_book` |

```bash
python manage.py setup_groups
```

`BookCreateView`/`BookUpdateView`/`BookDeleteView` захищені
`LoginRequiredMixin` + `PermissionRequiredMixin`
(`permission_required = "catalog.add_book"` тощо). Завдяки тому, як
Django реалізує `AccessMixin.handle_no_permission()`, **без**
`raise_exception = True` вже працює правильно:
- анонімний користувач → редирект на `/accounts/login/?next=...`
- автентифікований, але без потрібного права → `403 Forbidden`

(Якщо виставити `raise_exception = True` вручну на в'юсі — цей атрибут
спільний для обох міксинів, і анонімні користувачі теж почнуть
отримувати 403 замість редиректу на логін. Перевірено на практиці —
саме тому в коді цього атрибута немає.)

У шаблонах кнопки "Додати книгу"/"Редагувати"/"Видалити" ховаються,
якщо в поточного користувача немає відповідного права
(`{% if perms.catalog.add_book %}` тощо).

## Django Debug Toolbar

Підключено в `INSTALLED_APPS`/`MIDDLEWARE` і активний лише при
`DEBUG = True`. URL `/__debug__/` домонтовується умовно в
`config/urls.py`. `INTERNAL_IPS = ['127.0.0.1']` — тулбар показується
лише при зверненні з localhost.

## Логування (`LOGGING` у `settings.py`)

- `logs/app.log` — загальний лог застосунку (Django + `catalog` +
  `accounts`): створення/оновлення/видалення книг, реєстрації, логіни.
- `logs/requests.log` — окремий лог усіх HTTP-запитів від власного
  middleware (нижче).
- Обидва файли — `RotatingFileHandler` (1 МБ, 3 бекапи), плюс дублювання
  в консоль. Папка `logs/` створюється автоматично при старті
  (`LOGS_DIR.mkdir(exist_ok=True)`), у git не комітиться.

## Власний middleware (`config/middleware.py`)

`RequestLoggingMiddleware` логує кожен запит: метод, повний шлях,
статус-код відповіді, тривалість обробки в мс та ім'я користувача
(або `anonymous`). Приклад рядка логу:

```
INFO config.middleware: POST /books/add/ -> 302 (24.5 ms) [user=librarian]
```

Middleware підключено після `AuthenticationMiddleware` (щоб
`request.user` уже був доступний) і перед Debug Toolbar.

## Тестові користувачі (для ручної перевірки)

Після `migrate` і `setup_groups` можна створити:

```bash
python manage.py shell -c "
from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group
User = get_user_model()

librarian = User.objects.create_user('librarian', password='librarian12345')
librarian.groups.add(Group.objects.get(name='Бібліотекарі'))

customer = User.objects.create_user('customer', password='customer12345')
customer.groups.add(Group.objects.get(name='Клієнти'))
"
```

Перевірено вручну: анонім при спробі `/books/add/` отримує редирект на
логін; `customer` при тій самій спробі отримує `403`; `librarian`
успішно створює книгу, і в неї коректно проставляється `created_by`.

## Кошик, замовлення та оплата (застосунок `orders`)

### Моделі

- **Order** — `user`, `full_name`, `email`, `phone`, `status` (`pending` / `paid` / `cancelled`),
  `stripe_session_id`, `stripe_payment_intent_id`, `created_at`, `updated_at`, `paid_at`;
  метод `get_total_cost()`.
- **OrderItem** — `order` (FK, `related_name="items"`), `book` (FK, `SET_NULL`), `book_title`, `price`,
  `quantity`. Назва й ціна **копіюються** в рядок на момент замовлення, тож історія не змінюється,
  якщо книгу потім подорожчає, перейменують чи видалять. Є `CheckConstraint(quantity >= 1)`.

### Кошик (`orders/cart.py`)

Клас `Cart(request)` зберігає в `request.session` лише `{id_книги: кількість}` (ціни завжди беруться
з БД). Методи: `add(book, quantity, override_quantity)` (кількість обмежується залишком на складі),
`remove(book)`, `clear()`, а також `__iter__`, `__len__`, `get_total_price()`. Лічильник у navbar
доступний усюди через context processor. Дії з кошиком — лише POST (з CSRF); `?next=` перевіряється
проти open redirect.

### Створення замовлення в `transaction.atomic` (`orders/services.py`)

`create_order()` в одній транзакції: блокує рядки книг (`select_for_update`, порядок за pk — без
deadlock), перевіряє залишок, створює `Order` + `OrderItem` і зменшує `Book.stock`. Якщо хоча б однієї
книги бракує — **відкочується все** (ні замовлення, ні списань). Перевірено тестом на PostgreSQL: два
одночасні замовлення на останній примірник завершуються так, що проходить рівно одне; без
`select_for_update` цей тест падає (обидва проходять).

### Stripe Checkout

1. `/orders/checkout/` (потрібен вхід): форма контактів -> `create_order` -> `stripe.checkout.Session.create`
   -> редірект 303 на сторінку оплати Stripe. Кошик очищається лише після успішного створення сесії;
   якщо Stripe недоступний, замовлення скасовується, книги повертаються на склад, кошик лишається.
2. Після оплати Stripe повертає клієнта на `/orders/<id>/success/?session_id=...`. Статус перевіряється
   **запитом до Stripe**, а не довірою до параметра URL.
3. Паралельно Stripe шле вебхук `POST /stripe/webhook/`: `checkout.session.completed` -> замовлення
   `paid`; `checkout.session.expired` -> замовлення скасовується, склад відновлюється. Підпис
   перевіряється через `STRIPE_WEBHOOK_SECRET`. Обидва канали ідемпотентні.
4. Неоплачене замовлення можна оплатити повторно (`Оплатити зараз`) або скасувати на сторінці замовлення.

**Покращення за результатами AI code review** (деталі й докази — в [`AI_REVIEW.md`](AI_REVIEW.md)):

- **Сума й валюта** платежу звіряються із замовленням (вебхук і сторінка успіху): розбіжність → замовлення
  не оплачується, у логах `ERROR`.
- Будь-який збій після створення замовлення (не лише помилка Stripe) знімає резерв книг на складі.
- **Прострочені замовлення**: `python manage.py cancel_stale_orders [--minutes N]` скасовує неоплачені
  замовлення, старші за час життя Stripe-сесії + 10 хв, і повертає книги на склад. У `docker-compose.yml`
  це робить задача Celery Beat `orders.cancel_stale_orders` кожні 10 хвилин — страховка, якщо вебхук `checkout.session.expired` не налаштований.
- Вебхук з некоректним `order_id` повертає 200 (а не 500, який змушував би Stripe ретраїти подію днями).
- Кнопка «Перейти до оплати» блокується після кліку (захист від подвійного замовлення).

**Налаштування (тестовий режим):**

1. Створіть акаунт на stripe.com, у Dashboard (режим *Test*) візьміть `sk_test_...` і `pk_test_...`.
2. Впишіть їх у `.env` (`STRIPE_SECRET_KEY`, `STRIPE_PUBLISHABLE_KEY`), потім `docker compose up -d`.
3. Тестова картка: `4242 4242 4242 4242`, будь-яка майбутня дата, будь-який CVC.
4. Вебхук (необов'язково для демо, бо success-сторінка теж перевіряє оплату): встановіть
   [Stripe CLI](https://stripe.com/docs/stripe-cli) і виконайте
   `stripe listen --forward-to localhost:8000/stripe/webhook/` — він виведе `whsec_...`,
   впишіть його в `STRIPE_WEBHOOK_SECRET`.

Валюта — `STRIPE_CURRENCY` (за замовчуванням `uah`); суми беруться з цін книг без конвертації. Якщо
Stripe відхилить валюту для вашого акаунта, поставте `usd` або `eur`.

### Email

Після успішного оформлення (коли платіжну сесію створено) клієнту йде лист (текст + HTML) зі складом
замовлення. Сервіс `create_order` за замовчуванням ставить лист у `transaction.on_commit`, тобто він
надсилається лише після коміту (при відкаті листа немає); у потоці оформлення з оплатою лист
надсилається вже після створення Stripe-сесії, щоб клієнт не отримував лист про замовлення, яке
одразу скасувалось. Збій SMTP логується і не ламає замовлення.

Django 6.1 налаштовує пошту через `MAILERS` (старі `EMAIL_*` застаріли). Без `EMAIL_HOST` у `.env`
листи друкуються в консоль (`docker compose logs web`); для реальної відправки задайте
`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`.

### Адмінка

`OrderAdmin` з `OrderItemInline` (книга через autocomplete, ціна, кількість, сума рядка), фільтри за
статусом і датою, пошук за номером/email/ім'ям/користувачем, сума замовлення рахується в БД одним запитом.

### Тести (Django TestCase, `orders/tests.py`)

Нові тести — на pytest, див. розділ «Тести (pytest-django)». Ці також запускаються через `pytest`
або:

```bash
# локально (SQLite; у PowerShell: $env:DB_ENGINE="sqlite")
DB_ENGINE=sqlite python manage.py test
# або в Docker (PostgreSQL)
docker compose exec web python manage.py test
```

Охоплено: кошик, створення замовлення і відкат, лист лише після коміту, конкурентні замовлення,
Stripe-потік (виклики до Stripe замокано), вебхук з **реальним HMAC-підписом**, права доступу, адмінка.
Під час тестів Redis не потрібен.

## Інтернаціоналізація (українська + англійська)

- **Мова-першоджерело — українська**: усі рядки в коді й шаблонах (msgid) українські, англійський
  переклад — у `locale/en/LC_MESSAGES/django.po`. Каталог `locale/uk` теж повний і потрібен для правильних
  форм множини (`1 примірник` / `2 примірники` / `5 примірників`, у CLDR для `uk` чотири форми).
- Перекладено: **моделі** (`verbose_name`, `help_text`, choices статусу, `Meta`), **форми** (підписи, підказки),
  **адмінку**, **шаблони** (`{% trans %}`, `{% blocktrans %}`, множина через `{% plural %}`), **повідомлення**
  у views/сервісах (`gettext`, `ngettext`), **листи** (тема й тіло — мовою активного запиту).
- `LocaleMiddleware` визначає мову: cookie `django_language` → `Accept-Language` → `LANGUAGE_CODE='uk'`.
  У navbar — перемикач **UK / EN** (POST на `/i18n/setlang/`). Числа й дати локалізуються
  (`900,00` в uk, `900.00` в en).
- Рядок у коді позначається так: `_("Текст")` (`gettext_lazy` у моделях/формах, `gettext` у views).

**Робота з перекладами** (потрібен GNU gettext: `apt install gettext` / на Windows — gettext для Windows):

```bash
python manage.py makemessages -l uk -l en --no-location --ignore="tests/*" --ignore="*/tests.py"
# впишіть нові англійські переклади у словник EN в locale/fill_translations.py, потім:
python locale/fill_translations.py       # заповнює en (переклади) та uk (msgid -> msgstr, форми множини)
python manage.py compilemessages          # створює django.mo
```

Файли `.mo` закомічені, тож для запуску проєкту gettext не потрібен. Тести
(`tests/test_i18n.py`) перевіряють: немає неперекладених/fuzzy записів, плейсхолдери збігаються, `.mo`
актуальний, **`.po` не відстає від коду** (свіжий `makemessages` у копії проєкту), форми множини uk/en,
перемикання мови, переклад сторінок, листів, адмінки та локалізацію чисел.

## Async views (`catalog/async_views.py`)

Пʼять `async def` views з асинхронним ORM (JSON API, лише GET):

| URL | Що робить | Async-можливості |
|---|---|---|
| `/api/books/?q=&category=&limit=` | пошук книг | `async for`, `acount()`, `asyncio.gather` |
| `/api/books/<id>/` | одна книга, 404 з перекладеним повідомленням | `aget()`, `select_related` |
| `/api/categories/` | категорії з кількістю книг | `annotate` + `async for` |
| `/api/stats/` | зведена статистика | `gather` з `acount`/`aaggregate` |
| `/api/low-stock/` | книги, що закінчуються (потрібне право `change_book`) | `await request.auser()`, `await user.ahas_perm()` |

Нюанси: в async-коді не можна звертатися до лінивих зв'язків і `request.user` напряму (це синхронний
доступ до БД) — тому `select_related()` і `auser()`. `RequestLoggingMiddleware` зроблено sync+async
(`async_capable`), щоб не ламати async-ланцюжок. Docker-образ працює через
**Gunicorn + UvicornWorker (ASGI)**, а NGINX проксіює HTTP та віддає статику.
Чесне застереження: драйвер Django ORM не є повністю async, тому `gather` не гарантує
паралельне виконання SQL. Debug Toolbar — sync-middleware, Django адаптує його автоматично.

## REST API (Django REST Framework)

Базові адреси: ресурси — `/api/v1/…`, автентифікація — `/api/auth/token/…`, документація — **`/api/docs/`**.

| Що | URL |
|---|---|
| Swagger UI (інтерактивна документація) | `/api/docs/` |
| ReDoc | `/api/redoc/` |
| OpenAPI-схема (YAML/JSON) | `/api/schema/` |
| Корінь API (перелік ресурсів) | `/api/v1/` |

Swagger/ReDoc віддаються зі **статики** проєкту (`drf-spectacular-sidecar`), без CDN. Схема перевіряється тестом
(`spectacular --validate --fail-on-warn` — жодних попереджень).

### Ресурси (ViewSets + роутер)

| Ресурс | Ендпоінти | Хто може |
|---|---|---|
| **Books** `/api/v1/books/` | list, retrieve, create, update, partial_update, destroy | читання — всі; запис — див. «Права» |
| **Categories** `/api/v1/categories/` (за slug) | list, retrieve (з вкладеними книгами), create, update, destroy | читання — всі; запис — лише адміністратор; видалення категорії з книгами → `409` |
| **Cart** `/api/v1/cart/` | list, create (додати), partial_update (кількість), destroy, `summary/`, `clear/` | лише автентифіковані, лише свій кошик |
| **Orders** `/api/v1/orders/` | list, retrieve, create (з кошика), `{id}/cancel/`, `{id}/pay/` | лише автентифіковані; власні замовлення |

**Вкладені серіалізатори:** книга містить вкладену `category`; категорія в деталях — вкладені `books` (перші 20);
замовлення — вкладені `items`, а в них — вкладена `book`; позиція кошика — вкладена `book`.
Запис книги — через `category_id` (читання — вкладений об'єкт `category`).

### Автентифікація (JWT, `djangorestframework-simplejwt`)

```bash
# 1. отримати пару токенів
curl -X POST http://localhost:8000/api/auth/token/ -H "Content-Type: application/json" \
     -d '{"username": "alisa", "password": "..."}'          # -> {"access": "...", "refresh": "..."}

# 2. звертатися до API з access-токеном
curl http://localhost:8000/api/v1/cart/ -H "Authorization: Bearer <access>"

# 3. оновити токен (refresh ротується: старий одразу потрапляє в чорний список)
curl -X POST http://localhost:8000/api/auth/token/refresh/ -d '{"refresh": "<refresh>"}' -H "Content-Type: application/json"
```

| Ендпоінт | Призначення |
|---|---|
| `POST /api/auth/token/` | отримати `access` + `refresh` |
| `POST /api/auth/token/refresh/` | новий `access` (і новий `refresh`, старий відкликається) |
| `POST /api/auth/token/verify/` | перевірити токен (200 — дійсний) |
| `POST /api/auth/token/blacklist/` | вийти: відкликати `refresh` |

Час життя: `access` — 30 хв, `refresh` — 7 днів (`JWT_ACCESS_MINUTES`, `JWT_REFRESH_DAYS` у `.env`).
У Swagger UI: **Authorize** → вставити `access`-токен.

### Права доступу (`api/permissions.py`)

| Клас | Правило |
|---|---|
| `IsAuthenticated` | кошик і замовлення; анонім → `401` |
| `IsAdminUser` | адміністратор (`is_staff`) може змінювати **будь-яку** книгу |
| `IsAdminOrReadOnly` (власний) | категорії: читати — всі, змінювати — лише `is_staff` |
| `IsOwnerOrReadOnly` (власний) | змінювати об'єкт може лише його власник (`created_by` для книг, `user` для замовлень) |

Книги: `IsAdminUser | (DjangoModelPermissionsOrAnonReadOnly & IsOwnerOrReadOnly)` — тобто адмін змінює будь-яку
книгу, а «бібліотекар» (група з правами `add/change/delete_book`) — лише власні. Звичайний користувач без прав → `403`,
анонім → `401`. Замовлення: адміністратор бачить усі, але **скасувати/оплатити чуже не може** (`403`).

### Пагінація, фільтри, пошук, сортування

* Пагінація — **20 елементів на сторінку** (`?page=2`; `?page_size=` до 100). Формат: `{count, next, previous, results}`.
* Фільтри книг (`django-filter`): `?category=<slug>`, `?category_id=`, `?author=`, `?price_min=`, `?price_max=`, `?in_stock=true|false`.
* Пошук `?search=` (назва, автор, опис; кирилиця без урахування регістру), сортування `?ordering=price` / `-price` / `title` / `created_at`.
* Замовлення: `?status=pending|paid|cancelled`, `?created_after=YYYY-MM-DD`, `?created_before=`.

```bash
curl "http://localhost:8000/api/v1/books/?category=fantasy&price_max=500&in_stock=true&ordering=-price"
```

### Кошик і замовлення

Веб-сайт тримає кошик у сесії, а JWT-клієнт сесій не має, тому для API кошик **зберігається в БД** (`orders.CartItem`)
і прив'язаний до користувача. Це окремі кошики: додане через сайт не видно в API й навпаки.

1. `POST /api/v1/cart/` `{"book_id": 1, "quantity": 2}` → `201` (нова позиція) або `200` (збільшено кількість).
   Більше, ніж є на складі → `400`.
2. `POST /api/v1/orders/` `{"full_name", "email", "phone"}` → атомарно резервує книги, створює замовлення з кошика,
   очищає кошик; лист клієнту — після коміту. Порожній кошик або нестача на складі → `400` (нічого не змінюється).
3. `POST /api/v1/orders/{id}/pay/` → `{"checkout_url": "https://checkout.stripe.com/…"}`; клієнт відкриває це посилання.
   Підтвердження оплати приходить вебхуком Stripe (`/stripe/webhook/`) — після цього `status` стає `paid`.
4. `POST /api/v1/orders/{id}/cancel/` — скасувати неоплачене замовлення (книги повертаються на склад).

### Throttling (ліміти запитів)

| Область | Ліміт за замовчуванням | Змінна `.env` |
|---|---|---|
| анонім (за IP) | 100 / година | `API_THROTTLE_ANON` |
| автентифікований користувач | 1000 / година | `API_THROTTLE_USER` |
| `auth` — усі `/api/auth/token/*` (захист від перебору паролів) | 10 / хвилину | `API_THROTTLE_AUTH` |
| `orders` — створення, оплата, скасування замовлень | 30 / година | `API_THROTTLE_ORDERS` |

Перевищення → `429 Too Many Requests` із заголовком `Retry-After`. Лічильники лежать у кеші (Redis у Docker).
За reverse-проксі задайте `API_NUM_PROXIES`, щоб ліміти рахувались за реальним IP клієнта.

### CORS (`django-cors-headers`)

Дозволені джерела — `CORS_ALLOWED_ORIGINS` у `.env` (за замовчуванням `localhost:3000`, `127.0.0.1:3000`, `localhost:5173`).
CORS діє **лише для `/api/*`**; cookie не передаються (`CORS_ALLOW_CREDENTIALS=False`, JWT іде в заголовку `Authorization`).
Чужі джерела не отримують заголовків `Access-Control-*`, тож браузер блокує їхні запити.

### Тести API

```bash
pytest tests/api            # 148 тестів на APIClient (справжні JWT-токени)
```

Охоплено: JWT (отримання, ротація, чорний список, прострочений токен), книги (пагінація, фільтри, пошук, права, власність),
категорії, кошик (склад, ізоляція між користувачами), замовлення (atomic, відкат, cancel/pay з моком Stripe),
throttling (з підміною лімітів), CORS (preflight, чужі джерела), документація (валідність схеми), наскрізні сценарії
(вхід → кошик → замовлення → оплата → вебхук → «оплачено») та локалізація повідомлень.

## Тести (pytest-django)

```bash
pip install -r requirements-dev.txt
pytest                                  # усі тести + coverage (поріг 70%); локально на SQLite
pytest tests/unit -k cart --no-cov      # вибірково, без coverage
pytest --cov-report=html                # HTML-звіт у htmlcov/
# у Docker (PostgreSQL):
INSTALL_DEV=true docker compose up --build -d
docker compose exec web pytest
```

| Набір | Файли | Тестів |
|---|---|---|
| Unit: моделі | `tests/unit/test_models.py` | 24 |
| Unit: форми | `tests/unit/test_forms.py` | 20 |
| Unit: views | `tests/unit/test_views.py` | 28 |
| Unit: кошик, сервіси/платежі/email, команди/middleware | `test_cart.py`, `test_services.py`, `test_management_and_infra.py` | 48 |
| **Integration: користувацькі сценарії** | `tests/integration/test_user_flows.py` | **18** |
| **REST API (APIClient)** | `tests/api/` | **148** |
| Async views | `tests/test_async_views.py` | 16 |
| i18n | `tests/test_i18n.py` | 29 |
| Попередні Django-TestCase | `orders/tests.py` | 53 |
| AI-згенеровані тести моделей | `tests/ai_generated/test_ai_models.py` | 55 |
| Тести-відтворювачі знахідок AI-ревʼю | `tests/unit/test_review_regressions.py` | 18 |
| Тести документації (docstrings) | `tests/unit/test_docstrings.py` | 8 |

Разом **465 тестів** (463 проходять на SQLite і на PostgreSQL, 2 пропускаються — залежать від СУБД);
покриття **95%** при порозі 70% (звіти — в розділі «Звіти покриття»).

- **factory-boy**: `tests/factories.py` (`UserFactory`, `CategoryFactory`, `BookFactory`, `OrderFactory(items=[(book, qty)])`, …).
- **Моки зовнішніх сервісів**: Stripe (`mock_stripe` — `Session.create/retrieve`), email (locmem outbox +
  `mock.patch` збою SMTP). Вебхуки перевіряються зі **справжнім HMAC-підписом**.
- Інтеграційні сценарії: реєстрація/логін/`next`, кошик та його збереження після логіну, повна покупка
  (успіх-сторінка і вебхук), прострочена/скасована оплата, збій Stripe + повторна спроба, «остання книга»,
  права бібліотекаря/клієнта, приватність замовлень, адмінка, перемикання мови (в т.ч. мова листа), async API.
- Тести повторювані: пройдено в довільному порядку (pytest-randomly) двічі без збоїв; фікстура скидає
  мову між тестами (`LocaleMiddleware` інакше «протікає» мовою між тестами).
- Тест на конкурентні замовлення потребує PostgreSQL (у SQLite немає `select_for_update`) і пропускається на SQLite.

## Звіти покриття

| Звіт | Що вимірює | Результат |
|---|---|---|
| [`reports/coverage_models.txt`](reports/coverage_models.txt) (+ `html_models/`, `coverage_models.xml`) | **лише AI-тести** моделей `Category`, `Book`, `Order`/`OrderItem` → `catalog/models.py`, `orders/models.py` | **98%** (поріг завдання — 60%) |
| [`reports/coverage_full.txt`](reports/coverage_full.txt) (+ `html_full/index.html`, `coverage_full.xml`) | весь проєкт, усі тести | **95%** (поріг у `pytest.ini` — 70%) |

Відтворити: `pytest` (повний звіт, поріг 70%) або
`pytest tests/ai_generated -o addopts="" --cov=catalog.models --cov=orders.models --cov-branch --cov-report=term-missing --cov-fail-under=60`.
HTML-звіт: `pytest --cov-report=html:reports/html_full`, відкрити `reports/html_full/index.html`.

## AI Usage

Для покращення проєкту використано **Claude** (Anthropic) у чаті. Робота розбита на три частини; результат
кожної **перевірявся запуском тестів**, а не приймався на віру.

| Частина | Що зробив AI | Як перевірено | Де деталі |
|---|---|---|---|
| **Code review** 3 views (`CheckoutView`, `stripe_webhook`, `BookListView`) | 18 знахідок із серйозністю та фіксами | кожну знахідку відтворено тестом на оригінальному коді (`16 failed`) → після фіксу `18 passed`; 4 поради відхилено з поясненням | [`AI_REVIEW.md`](AI_REVIEW.md) |
| **Генерація тестів** для `Category`, `Book`, `Order` | 55 тестів (+ перевірка, що в кожному є коментар `Generated with AI, reviewed and modified`) | прогін, ручне ревʼю (прибрано умовну логіку в тестах), **мутаційна перевірка 14/14**, покриття модулів моделей 98% | `tests/ai_generated/`, `AI_REVIEW.md` §2 |
| **Документація** | docstrings для всіх 52 об'єктів у views (було 22 без docstring), оновлення README, цей розділ | AST-аудит + тест-сторож `test_docstrings.py` | `AI_REVIEW.md` §3 |

**Що AI знайшло, чого не було видно:** «витік складу» після нетипового винятку, вічний резерв без вебхука,
довіру до суми з вебхука, нестабільну пагінацію й — через генерацію тестів — **відсутню валідацію `Book.price`**
(від'ємна ціна проходила; виправлено валідатором, `CheckConstraint` і міграцією).

**Обмеження й чесні застереження:**

- Поради AI не застосовувались механічно: 4 з 18 відхилено (наприклад, «одна транзакція навколо виклику Stripe»
  блокувала б рядки книг на час мережевого запиту), 5 відкладено (черга листів, `pg_trgm`, кеш категорій тощо).
- Зелені тести чернетки не означають якісних тестів — тому застосовано мутаційну перевірку.
- Інтеграцію зі Stripe перевірено на моках і справжніх HMAC-підписах вебхука; реальний платіж у тестовому
  режимі Stripe потрібно виконати вручну (ключі — у `.env`).
- Усі промпти — в [`AI_PROMPTS.md`](AI_PROMPTS.md) (розділ A — реальні запити, розділ B — відтворювані шаблони).

## Docker (docker-compose)

Шість сервісів (`docker-compose.yml`):

| Сервіс | Призначення |
|---|---|
| `db` | PostgreSQL, постійний `postgres_data` |
| `redis` | Redis DB `/0` broker, `/1` кеш і сесії, `/2` результати Celery |
| `web` | Gunicorn з ASGI workers, внутрішній порт `8000`; міграції, `collectstatic` |
| `celery` | Виконує фонові задачі email, CSV-звіти, очищення сесій, прострочені замовлення |
| `celery-beat` | Планувальник (один екземпляр) з `celerybeat_volume` |
| `nginx` | Reverse proxy, зовнішній порт `8000:80`, `/static/` читає з `static_volume` |

Виконайте `docker compose up --build -d`, відкрийте http://localhost:8000/.
Адмінка: http://localhost:8000/admin/ · Health: http://localhost:8000/health/.

```bash
docker compose ps
docker compose logs -f web celery celery-beat nginx
docker compose exec web python manage.py createsuperuser
docker compose exec web python manage.py seed_demo_data
```

Сервіс `stale_orders` (shell-цикл) замінено на Celery Beat job, що запускає
`orders.cancel_stale_orders` кожні 10 хвилин. У web при старті виконується
`docker-entrypoint.sh`: `migrate` -> `collectstatic` -> `setup_groups` -> Gunicorn.

Кеш Redis застосовано до двох публічних async JSON views, фрагментів категорій
і low-level деталей книги. Інвалідація після успішного commit забезпечується
`catalog.signals`. **Повну таблицю вимог, перевірки, налаштування Celery і Sentry
див. у [`DEPLOYMENT_CACHE_CELERY.md`](DEPLOYMENT_CACHE_CELERY.md).**

Змінні оточення беруться з `.env`, шаблон — `.env.example`. `DEBUG=False` і справжні
секрети необхідні для production. В Docker `REDIS_URL` перевизначається
на `redis://redis:6379/1`. Листи без SMTP друкуються в `docker compose logs celery`.

### Перенесення даних SQLite → PostgreSQL

1. Покладіть свій `db.sqlite3` у папку `legacy/` (на ній схема має бути
   актуальною, тобто на ній раніше виконувався `python manage.py migrate`).
2. Запустіть `docker compose up -d` (БД вже мігрована entrypoint-ом).
3. Виконайте:

```bash
docker compose exec web python manage.py migrate_sqlite_to_postgres
```

Команда робить `dumpdata` зі SQLite (аліас `sqlite_legacy`) у тимчасовий
UTF-8 JSON і `loaddata` у PostgreSQL. `ContentType`, `Permission` та сесії
не переносяться (Django створює їх сам), групи й права користувачів
переносяться через natural keys. Sequences PostgreSQL скидаються
автоматично, тож нові записи не конфліктують за id. Команду можна
запускати повторно. Якщо в PostgreSQL уже є користувач з таким самим
іменем, але іншим id (типово — суперкористувач із `DJANGO_SUPERUSER_*`),
команда зупиниться з поясненням, нічого не змінивши.

Перенесення робиться всередині контейнера, тому не залежить від Windows:
дамп створюється в UTF-8 (у PowerShell `>` дав би UTF-16 і зламав би кирилицю).

## Запуск без Docker (SQLite)

> У `.env` за замовчуванням `DB_ENGINE=postgres` (для Docker). Щоб запускати
> проєкт локально на SQLite, змініть там на `DB_ENGINE=sqlite`.


```bash
python -m venv .venv
source .venv/bin/activate        # Windows: .venv\Scripts\activate
pip install -r requirements.txt

python manage.py migrate
python manage.py createsuperuser
python manage.py setup_groups         # групи "Бібліотекарі"/"Клієнти" + права
python manage.py seed_demo_data       # тестові категорії та книги
python manage.py demo_orm_queries     # приклади ORM-запитів у консоль

python manage.py runserver
```

Адмінка: `http://127.0.0.1:8000/admin/`
Сайт: `http://127.0.0.1:8000/`
Debug Toolbar: панель праворуч на будь-якій сторінці при `DEBUG=True`


## Інтеграція зі складовим сервісом (ProjectB)

Описано в кореневому `../README.md`. Код: `orders/warehouse.py` (HTTP-клієнт з JWT, таймаутами й класифікацією помилок),
`orders/tasks.py` (`sync_order_with_warehouse`, `reconcile_warehouse`), хуки в `orders/services.py`,
`GET /api/v1/books/{id}/availability/`. Вмикається `WAREHOUSE_ENABLED=True` + `WAREHOUSE_API_URL/USER/PASSWORD`.
Тести: `tests/integration_warehouse/`.
