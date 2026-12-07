# Rezerwacja miejsc

Aplikacja do rezerwacji miejsc na wydarzenia (koncert, seans filmowy, spektakl teatralny). Użytkownik wybiera
wydarzenie, wolne miejsce i podaje e-mail, a rezerwacja jest zapisywana w bazie danych.
Moduły bonusowe: cache (Redis), monitoring (Prometheus + Grafana), skalowanie (Nginx) oraz alerty / detekcja anomalii.

## Architektura

| Kontener | Obraz / technologia | Port na hoście | Rola |
|---|---|---|---|
| `frontend` | własny obraz (Streamlit) | 8501 | interfejs, komunikuje się z API przez `nginx` |
| `nginx` | `nginx:alpine` | 8000 | reverse proxy / load balancer rozdzielający ruch między repliki backendu |
| `backend` | własny obraz (FastAPI, uvicorn) | brak | bezstanowe API (HTTP + JSON), jedyny kontener łączący się z bazą |
| `db` | `postgres:16-alpine` | brak | baza danych, dostępna tylko w sieci Compose |
| `redis` | `redis:7-alpine` | brak | cache listy miejsc |
| `prometheus` | `prom/prometheus:v3.16.0` | 9090 | zbieranie metryk z backendu |
| `grafana` | `grafana/grafana:13.3.2` | 3000 | dashboard z metrykami |

Kolejność startu pilnują healthchecki (`depends_on` z `condition: service_healthy`).
Komunikacja odbywa się przez dwie jawnie zdefiniowane sieci Docker (`bridge`):
- `backend_net` – `db`, `redis`, `backend` (baza i cache są odizolowane od reszty kontenerów),
- `app_net` – `nginx`, `backend`, `frontend`, `prometheus`, `grafana`.

## Uruchomienie

Po sklonowaniu repozytorium wystarczy jedna komenda (bez ręcznych kroków):

```
docker compose up --build
```

- Aplikacja: http://localhost:8501
- Dokumentacja API: http://localhost:8000/docs
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (domyślnie `admin` / `changeme` lub dane z `.env`)

Zatrzymanie: `docker compose down` (z `-v` usuwa też dane). Po zmianie `db/init.sql`
trzeba użyć `docker compose down -v`, bo skrypt wykonuje się tylko na pustym wolumenie.

## Konfiguracja

Domyślne wartości zmiennych są ustawione w `docker-compose.yaml`, dzięki czemu projekt
uruchamia się od razu z czystego klonu. Własne wartości można opcjonalnie nadpisać
w pliku `.env` (wzór w `.env.example`, plik `.env` nie jest w repozytorium).

| Zmienna | Domyślna wartość | Opis |
|---|---|---|
| `POSTGRES_USER` | `postgres` | użytkownik bazy |
| `POSTGRES_PASSWORD` | `changeme` | hasło do bazy |
| `POSTGRES_DB` | `rezerwacje` | nazwa bazy |
| `GRAFANA_USER` | `admin` | login administratora Grafany |
| `GRAFANA_PASSWORD` | `changeme` | hasło administratora Grafany |

`DATABASE_URL`, `REDIS_HOST` (backend) i `BACKEND_URL` (frontend) ustawia `docker-compose.yaml`.

## Baza danych

Oficjalny obraz PostgreSQL, dane na nazwanym wolumenie `db_data`, port bazy nie jest
publikowany. Schemat i dane startowe tworzy `db/init.sql` (przy pierwszym starcie).

| Tabela | Kolumny |
|---|---|
| `events` | `id`, `name` |
| `seats` | `id`, `event_id` (-> `events`), `label` |
| `reservations` | `id`, `seat_id` (-> `seats`, unikalne), `email`, `created_at` |
| `reservation_history` | `id`, `reservation_id`, `action`, `changed_by`, `changed_at`, `old_data`, `new_data` |
| `alerts` | `id`, `rule`, `email`, `message`, `created_at` |

Unikalność `reservations.seat_id` gwarantuje, że jedno miejsce ma najwyżej jedną rezerwację.

## Frontend

Aplikacja ma cztery widoki, wybierane w menu bocznym:

1. **Rezerwacja miejsc**: wybór wydarzenia, tabela miejsc ze statusem (wolne / zajęte),
   wybór wolnego miejsca, e-mail i przycisk "Zarezerwuj".
2. **Lista rezerwacji**: tabela wszystkich rezerwacji oraz anulowanie wybranej rezerwacji.
3. **Historia zmian**: historia wybranej rezerwacji (kto, kiedy i co zmienił).
4. **Alerty**: tabela wykrytych anomalii (reguła, e-mail, czas, opis).

W menu bocznym jest też pole "Twój e-mail", którego wartość frontend wysyła w nagłówku
`X-User` przy usuwaniu rezerwacji

## API

| Metoda | Ścieżka | Opis | Kody |
|---|---|---|---|
| GET | `/health` | stan backendu i bazy | 200, 503 |
| GET | `/metrics` | metryki Prometheus | 200 |
| GET | `/events` | lista wydarzeń | 200 |
| GET | `/events/{event_id}/seats` | miejsca wydarzenia | 200, 404 |
| GET | `/reservations` | lista rezerwacji | 200 |
| GET | `/reservations/{reservation_id}` | jedna rezerwacja | 200, 404 |
| POST | `/reservations` | utworzenie rezerwacji | 201, 400, 404, 409 |
| DELETE | `/reservations/{reservation_id}` | usunięcie rezerwacji | 200, 404 |
| PATCH | `/reservations/{reservation_id}` | zmiana e-maila i/lub miejsca | 200, 400, 404, 409 |
| GET | `/reservations/{reservation_id}/history` | historia zmian rezerwacji | 200, 404 |
| GET | `/alerts` | lista wykrytych alertów (`?limit=50`) | 200, 400 |

## Format danych (JSON)

Błędy mają postać `{"detail": "opis błędu"}`.

### GET /health

Odpowiedź 200:

```json
{"status": "ok"}
```

Odpowiedź 503 (brak połączenia z bazą):

```json
{"detail": "Database unavailable"}
```

### GET /events

Odpowiedź 200:

```json
[
  {"id": 1, "name": "Koncert"},
  {"id": 2, "name": "Seans filmowy"},
  {"id": 3, "name": "Spektakl teatralny"}
]
```

### GET /events/{event_id}/seats

Odpowiedź 200 (`reserved` mówi, czy miejsce jest zajęte):

```json
[
  {"id": 1, "label": "A1", "reserved": false},
  {"id": 2, "label": "A2", "reserved": true}
]
```

Odpowiedź 404, gdy wydarzenie nie istnieje:

```json
{"detail": "Event not found"}
```

### GET /reservations

Odpowiedź 200:

```json
[{"id":2,"email":"aaa@wp.pl","created_at":"2026-10-31T15:47:30.865959+00:00","label":"A2","name":"Koncert"}]
```

Pola: `id` (numer rezerwacji), `email`, `created_at` (data utworzenia),
`label` (oznaczenie miejsca), `name` (nazwa wydarzenia).

### GET /reservations/{reservation_id}

Odpowiedź 200 (te same pola co element listy powyżej):

```json
{"id":2,"email":"aaa@wp.pl","created_at":"2026-10-31T15:47:30.865959+00:00","label":"A2","name":"Koncert"}
```

Odpowiedź 404:

```json
{"detail": "Rezerwacja o podanym ID nie istnieje"}
```

### POST /reservations

Żądanie:

```json
{"seat_id": 3, "email": "jan@example.com"}
```
| Pole | Typ | Wymagane | Opis |
|---|---|---|---|
| `seat_id` | liczba całkowita | tak | id miejsca |
| `email` | tekst | tak | adres e-mail (musi zawierać `@` i `.`) |

Odpowiedź 201:

```json
{
  "id": 1,
  "seat_id": 3,
  "email": "jan@example.com",
  "created_at": "2026-11-04T21:20:00.123456Z"
}
```

Błędy:

| Kod | Kiedy | Przykład `detail` |
|---|---|---|
| 400 | brak pola, `seat_id` nie jest liczbą, niepoprawny e-mail | `Niepoprawny format adresu e-mail` |
| 404 | miejsce o podanym id nie istnieje | `Miejsce o podanym ID nie istnieje` |
| 409 | miejsce jest już zarezerwowane | `To miejsce jest już zarezerwowane` |

### DELETE /reservations/{reservation_id}

Odpowiedź 200:

```json
{"message": "Rezerwacja została usunięta", "id": 1}
```

Odpowiedź 404:

```json
{"detail": "Rezerwacja o podanym ID nie istnieje"}
```

### PATCH /reservations/{reservation_id}

Zmienia e-mail i/lub miejsce rezerwacji. Pola, których nie podasz, zostają bez zmian.

Żądanie (przynajmniej jedno z pól):

```json
{"seat_id": 4, "email": "nowy@example.com"}
```

Opcjonalny nagłówek `X-User`.

Odpowiedź 200:

```json
{
  "id": 6,
  "seat_id": 4,
  "email": "nowy@example.com",
  "created_at": "2026-12-04T21:00:00.123456+00:00"
}
```

Błędy:

| Kod | Kiedy |
|---|---|
| 400 | pusty obiekt, nieznane pole, `seat_id` nie jest liczbą, niepoprawny e-mail |
| 404 | rezerwacja lub nowe miejsce nie istnieje |
| 409 | nowe miejsce jest już zarezerwowane |

### GET /reservations/{reservation_id}/history

Odpowiedź 200 (wpisy od najstarszego):

```json
[
  {
    "id": 6,
    "action": "created",
    "changed_by": "jan@example.com",
    "changed_at": "2026-12-04T21:00:00.123456+00:00",
    "old_data": null,
    "new_data": {"seat_id": 3, "email": "jan@example.com"}
  },
  {
    "id": 7,
    "action": "updated",
    "changed_by": "admin",
    "changed_at": "2026-12-04T21:05:00.654321+00:00",
    "old_data": {"seat_id": 3, "email": "jan@example.com"},
    "new_data": {"seat_id": 4, "email": "jan@example.com"}
  }
]
```

Odpowiedź 404, gdy dla podanego numeru nie ma żadnego wpisu:

```json
{"detail": "Brak historii dla rezerwacji o podanym ID"}
```

### Inne błędy

Gdy identyfikator w ścieżce nie jest liczbą (np. `/reservations/abc`) albo ciało
żądania nie jest obiektem JSON, FastAPI zwraca standardowy kod 422.



## Moduł bonusowy: cache (Redis)
Endpoint `GET /events/{event_id}/seats` jest najczęściej wywoływany, więc jego wynik
jest zapisywany w Redisie (klucz `seats:{event_id}`, TTL 60 s)

- pierwsze zapytanie czyta z bazy i zapisuje wynik w cache
- kolejne zapytania są obsługiwane z cache, bez dostępu do bazy
- po utworzeniu i po usunięciu rezerwacji cache miejsc jest czyszczony 
- gdy Redis jest niedostępny, backend czyta dane z bazy 

## Moduł bonusowy: monitoring (Prometheus + Grafana)

- backend wystawia metryki pod `GET /metrics` (zapytania HTTP i ich czasy oraz własne
  liczniki: `reservations_created_total`, `reservations_deleted_total`,
  `seats_cache_hits_total`, `seats_cache_misses_total`)
- Prometheus co 5 sekund pobiera metryki z backendu 
- Grafana ma automatycznie skonfigurowane źródło danych oraz dashboard
  "Rezerwacje - monitoring" 

  1..50 | ForEach-Object { curl.exe -s localhost:8000/events/1/seats | Out-Null }

## Moduł bonusowy: skalowanie (Nginx)

- backend jest bezstanowy (stan w PostgreSQL, wspólny cache w Redisie) i do każdej odpowiedzi
  dodaje nagłówek `X-Backend-Instance` z identyfikatorem kontenera (hostname)
- ruch do API przechodzi przez reverse proxy `nginx` (`nginx/nginx.conf`), który korzysta
  z DNS Dockera (`127.0.0.11`) i rozdziela zapytania między wszystkie uruchomione repliki backendu
- Prometheus używa `dns_sd_configs`, dzięki czemu automatycznie odkrywa i zbiera metryki z każdej
  repliki osobno, a dashboard Grafany pokazuje wykres „Zapytania na sekundę wg instancji backendu”

Uruchomienie z 3 replikami backendu:

docker compose up --build --scale backend=3 -d

Test obciążeniowy (wysyła 300 równoległych zapytań przez Nginx i wypisuje rozkład po instancjach):

py scripts/load_test.py


Dowód rozkładu ruchu:

- podsumowanie skryptu `scripts/load_test.py` (rozkład wg `X-Backend-Instance`)
- logi Nginx (`docker compose logs nginx` – różne adresy `upstream=...`) oraz logi replik (`docker compose logs backend`)
- Prometheus (`http://localhost:9090/targets` – 3 osobne instancje backendu) i Grafana (`http://localhost:3000` – panel „Zapytania na sekundę wg instancji backendu”)

## Moduł bonusowy: alerty / detekcja anomalii

Przy każdym utworzeniu rezerwacji (`POST /reservations`) backend sprawdza dwie proste reguły progowe na podstawie danych w PostgreSQL (bezstanowo, działa także przy skalowaniu):

- `too_many_reservations` – co najmniej 3 rezerwacje z tego samego adresu e-mail w ciągu ostatnich 60 sekund,
- `high_occupancy` – osiągnięcie co najmniej 80% zajętych miejsc dla danego wydarzenia.

Przekroczenie progu zapisuje wpis w tabeli `alerts` oraz zwiększa licznik Prometheusa `alerts_triggered_total{rule="..."}`. Wykryte alerty są dostępne przez `GET /alerts`, w zakładce **Alerty** we frontendzie oraz na panelu **„Alerty (detekcja anomalii)”** w Grafanie.

## Testy

Automatyczne testy endpointów backendu  znajdują się w katalogu backend/tests/:

- `backend/tests/test_events.py` – `GET /events`, `GET /events/{event_id}/seats` (200, 404, 422 i cache), `GET /health` (200, 503), `GET /metrics`
- `backend/tests/test_reservations.py` – `GET`, `POST`, `PATCH`, `DELETE` dla `/reservations` (wszystkie przypadki poprawne i błędów: 400, 404, 409, 422) oraz `GET /reservations/{reservation_id}/history` (weryfikacja zapisu historii zmian z nagłówkiem `X-User`)
- `backend/tests/test_alerts.py` – `GET /alerts` (200, 400, 422) oraz wyzwalanie obu reguł progowych (`too_many_reservations`, `high_occupancy`) i licznika `alerts_triggered_total`

Każdy test działa na prawdziwej bazie PostgreSQL wewnątrz transakcji wycofywanej (`ROLLBACK`) po zakończeniu testu, więc testy nie modyfikują istniejących danych aplikacji.

Uruchomienie testów jedną komendą:

docker compose run --rm --build backend pytest -v

Jeśli stos jest już uruchomiony (`docker compose up --build -d`), testy można też wywołać w działającym kontenerze:

docker compose exec backend pytest -v

## Wykorzystanie AI

- dashboard Grafany
- edycja README
- pokrycie testów
- dodanie danych startowych
- pomoc przy pisaniu frontendu
- pomoc przy pisaniu endpointu patch
