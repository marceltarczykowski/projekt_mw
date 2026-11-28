# Rezerwacja miejsc

Aplikacja do rezerwacji miejsc na wydarzenia (koncert, seans filmowy). Użytkownik wybiera
wydarzenie, wolne miejsce i podaje e-mail, a rezerwacja jest zapisywana w bazie danych.
Moduły bonusowe: cache (Redis) oraz monitoring (Prometheus + Grafana).

## Architektura

| Kontener | Obraz / technologia | Port na hoście | Rola |
|---|---|---|---|
| `frontend` | własny obraz (Streamlit) | 8501 | interfejs, komunikuje się wyłącznie z API backendu |
| `backend` | własny obraz (FastAPI, uvicorn) | 8000 | API (HTTP + JSON), jedyny kontener łączący się z bazą |
| `db` | `postgres:16-alpine` | brak | baza danych, dostępna tylko w sieci Compose |
| `redis` | `redis:7-alpine` | brak | cache listy miejsc |
| `prometheus` | `prom/prometheus` | 9090 | zbieranie metryk z backendu |
| `grafana` | `grafana/grafana` | 3000 | dashboard z metrykami |

Kolejność startu pilnują healthchecki (`depends_on` z `condition: service_healthy`).

## Uruchomienie

```
cp .env.example .env
docker compose up --build
```

- Aplikacja: http://localhost:8501
- Dokumentacja API: http://localhost:8000/docs
- Prometheus: http://localhost:9090
- Grafana: http://localhost:3000 (login i hasło z `.env`)

Zatrzymanie: `docker compose down` (z `-v` usuwa też dane). Po zmianie `db/init.sql`
trzeba użyć `docker compose down -v`, bo skrypt wykonuje się tylko na pustym wolumenie.

## Konfiguracja

Konfiguracja jest w zmiennych środowiskowych (plik `.env`, wzór w `.env.example`).
Plik `.env` nie jest w repozytorium.

| Zmienna | Opis |
|---|---|
| `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` | dostęp do bazy |
| `GRAFANA_USER`, `GRAFANA_PASSWORD` | administrator Grafany |

`DATABASE_URL`, `REDIS_HOST` (backend) i `BACKEND_URL` (frontend) ustawia `docker-compose.yaml`.

## Baza danych

Oficjalny obraz PostgreSQL, dane na nazwanym wolumenie `db_data`, port bazy nie jest
publikowany. Schemat i dane startowe tworzy `db/init.sql` (przy pierwszym starcie).

| Tabela | Kolumny |
|---|---|
| `events` | `id`, `name` |
| `seats` | `id`, `event_id` (-> `events`), `label` |
| `reservations` | `id`, `seat_id` (-> `seats`, unikalne), `email`, `created_at` |

Unikalność `reservations.seat_id` gwarantuje, że jedno miejsce ma najwyżej jedną rezerwację.

## Frontend

Dwa widoki (menu boczne): rezerwacja miejsc (wybór wydarzenia, miejsca i e-mail)
oraz lista rezerwacji z możliwością anulowania.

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
  {"id": 2, "name": "Seans filmowy"}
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
  