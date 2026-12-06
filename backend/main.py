import json
import os
import socket
import psycopg
import redis
from fastapi import FastAPI, HTTPException, Request, status, Header
from prometheus_client import Counter
from prometheus_fastapi_instrumentator import Instrumentator
from psycopg.errors import UniqueViolation
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

app = FastAPI()
INSTANCE_ID = socket.gethostname()


@app.middleware("http")
async def dodaj_naglowek_instancji(request: Request, call_next):
    response = await call_next(request)
    response.headers["X-Backend-Instance"] = INSTANCE_ID
    return response

#metryki Prometheus wystawia GET /metrics 
Instrumentator(excluded_handlers=["/metrics", "/health"]).instrument(app).expose(app)

RESERVATIONS_CREATED = Counter("reservations_created", "Liczba utworzonych rezerwacji")
RESERVATIONS_DELETED = Counter("reservations_deleted", "Liczba usuniętych rezerwacji")
CACHE_HITS = Counter("seats_cache_hits", "Trafienia w cache miejsc")
CACHE_MISSES = Counter("seats_cache_misses", "Pudła w cache miejsc")
ALERTS_TRIGGERED = Counter("alerts_triggered", "Liczba wygenerowanych alertów", ["rule"])
ALERTS_TRIGGERED.labels(rule="too_many_reservations")
ALERTS_TRIGGERED.labels(rule="high_occupancy")

# progi detekcji anomalii
ALERT_MAX_RESERVATIONS = 3
ALERT_WINDOW_SECONDS = 60
ALERT_OCCUPANCY_PERCENT = 80

#cache (Redis)
cache = redis.Redis(host=os.environ["REDIS_HOST"], port=6379, decode_responses=True)
CACHE_TTL = 60  # sekundy


def cache_get(key):
    try:
        return cache.get(key)
    except redis.RedisError:
        return None


def cache_set(key, value):
    try:
        cache.set(key, value, ex=CACHE_TTL)
    except redis.RedisError:
        pass


def clear_seats_cache():
    try:
        for key in cache.scan_iter("seats:*"):
            cache.delete(key)
    except redis.RedisError:
        pass


def get_conn():
    return psycopg.connect(os.environ["DATABASE_URL"], row_factory=dict_row)

def zapisz_historie(conn, reservation_id, action, changed_by, old=None, new=None):
    conn.execute(
        "INSERT INTO reservation_history "
        "(reservation_id, action, changed_by, old_data, new_data) "
        "VALUES (%s, %s, %s, %s, %s)",
        (
            reservation_id,
            action,
            changed_by,
            Jsonb(old) if old is not None else None,
            Jsonb(new) if new is not None else None,
        ),
    )


def sprawdz_alerty(conn, seat_id, email):
    wyzwolone = []

    liczba = conn.execute(
        "SELECT COUNT(*) AS cnt FROM reservation_history "
        "WHERE action = 'created' AND new_data->>'email' = %s "
        "AND changed_at >= now() - make_interval(secs => %s)",
        (email, ALERT_WINDOW_SECONDS),
    ).fetchone()["cnt"]
    if liczba >= ALERT_MAX_RESERVATIONS:
        msg = (
            f"Wykryto {liczba} rezerwacji dla {email} w ciągu ostatnich "
            f"{ALERT_WINDOW_SECONDS} s (próg: {ALERT_MAX_RESERVATIONS})"
        )
        conn.execute(
            "INSERT INTO alerts (rule, email, message) VALUES (%s, %s, %s)",
            ("too_many_reservations", email, msg),
        )
        wyzwolone.append("too_many_reservations")

    stan = conn.execute(
        """
        SELECT e.name AS event_name,
               COUNT(s.id) AS total,
               COUNT(r.id) AS reserved
        FROM seats s
        JOIN events e ON e.id = s.event_id
        LEFT JOIN reservations r ON r.seat_id = s.id
        WHERE s.event_id = (SELECT event_id FROM seats WHERE id = %s)
        GROUP BY e.id, e.name
        """,
        (seat_id,),
    ).fetchone()
    if stan and stan["total"] > 0:
        procent = int(stan["reserved"] * 100 / stan["total"])
        if procent >= ALERT_OCCUPANCY_PERCENT:
            msg = (
                f"Wydarzenie '{stan['event_name']}' osiągnęło {procent}% "
                f"obłożenia ({stan['reserved']}/{stan['total']} miejsc)"
            )
            conn.execute(
                "INSERT INTO alerts (rule, email, message) VALUES (%s, %s, %s)",
                ("high_occupancy", email, msg),
            )
            wyzwolone.append("high_occupancy")

    return wyzwolone

@app.get("/events")
def pokaz_wydarzenia():
    with get_conn() as conn:
        return conn.execute("SELECT id, name FROM events").fetchall()


@app.get("/events/{event_id}/seats")
def pokaz_miejsca(event_id: int):
    key = f"seats:{event_id}"
    cached = cache_get(key)
    if cached is not None:
        CACHE_HITS.inc()
        return json.loads(cached)

    CACHE_MISSES.inc()
    with get_conn() as conn:
        if not conn.execute("SELECT 1 FROM events WHERE id = %s", (event_id,)).fetchone():
            raise HTTPException(404, "Event not found")
        seats = conn.execute(
            """
            SELECT s.id, s.label, (r.id IS NOT NULL) AS reserved
            FROM seats s
            LEFT JOIN reservations r ON r.seat_id = s.id
            WHERE s.event_id = %s
            ORDER BY s.id
            """,
            (event_id,),
        ).fetchall()

    cache_set(key, json.dumps(seats))
    return seats


@app.get("/reservations")  # lista zasobów
def pokaz_rezerwacje():
    query = """
        SELECT reservations.id, reservations.email, reservations.created_at, seats.label, events.name
        FROM reservations
        JOIN seats ON reservations.seat_id = seats.id
        JOIN events ON seats.event_id = events.id
        ORDER BY reservations.id ASC
    """
    with get_conn() as conn:
        return conn.execute(query).fetchall()

@app.post("/reservations", status_code=201)
def stworz_rezerwacje(dane: dict, x_user: str = Header(default="anonymous")):
    if "seat_id" not in dane or "email" not in dane:
        raise HTTPException(status_code=400, detail="Brak wymaganych pól: seat_id oraz email")

    seat_id = dane["seat_id"]
    email = dane["email"]

    if not isinstance(seat_id, int):
        raise HTTPException(status_code=400, detail="Pole seat_id musi być liczbą całkowitą")

    if not isinstance(email, str) or "@" not in email or "." not in email:
        raise HTTPException(status_code=400, detail="Niepoprawny format adresu e-mail")

    with get_conn() as conn:
        seat = conn.execute("SELECT id FROM seats WHERE id = %s", (seat_id,)).fetchone()
        if seat is None:
            raise HTTPException(status_code=404, detail="Miejsce o podanym ID nie istnieje")

        istniejaca_rezerwacja = conn.execute(
            "SELECT id FROM reservations WHERE seat_id = %s", (seat_id,)
        ).fetchone()
        if istniejaca_rezerwacja is not None:
            raise HTTPException(status_code=409, detail="To miejsce jest już zarezerwowane")

        try:
            nowa = conn.execute(
                "INSERT INTO reservations (seat_id, email) VALUES (%s, %s) "
                "RETURNING id, seat_id, email, created_at",
                (seat_id, email),
            ).fetchone()
        except UniqueViolation:
            raise HTTPException(status_code=409, detail="To miejsce jest już zarezerwowane")

        zapisz_historie(
            conn, nowa["id"], "created", x_user,
            new={"seat_id": nowa["seat_id"], "email": nowa["email"]},
        )
        alerty = sprawdz_alerty(conn, seat_id, email)

    clear_seats_cache()
    RESERVATIONS_CREATED.inc()
    for rule in alerty:
        ALERTS_TRIGGERED.labels(rule=rule).inc()
    return nowa


@app.get("/reservations/{reservation_id}")  # pojedynczy zasób
def pobierz_id_rezerwacji(reservation_id: int):
    query = """
        SELECT reservations.id, reservations.email, reservations.created_at, seats.label, events.name
        FROM reservations
        JOIN seats ON reservations.seat_id = seats.id
        JOIN events ON seats.event_id = events.id
        WHERE reservations.id = %s
    """
    with get_conn() as conn:
        rezerwacja = conn.execute(query, (reservation_id,)).fetchone()
        if rezerwacja is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Rezerwacja o podanym ID nie istnieje"
            )
        return rezerwacja

@app.delete("/reservations/{reservation_id}")
def usun_rezerwacje(reservation_id: int, x_user: str = Header(default="anonymous")):
    with get_conn() as conn:
        usunieta = conn.execute(
            "DELETE FROM reservations WHERE id = %s RETURNING id, seat_id, email",
            (reservation_id,),
        ).fetchone()
        if usunieta is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="Rezerwacja o podanym ID nie istnieje",
            )

        zapisz_historie(
            conn, reservation_id, "deleted", x_user,
            old={"seat_id": usunieta["seat_id"], "email": usunieta["email"]},
        )

    clear_seats_cache()
    RESERVATIONS_DELETED.inc()
    return {"message": "Rezerwacja została usunięta", "id": reservation_id}

@app.patch("/reservations/{reservation_id}")
def zmien_rezerwacje(reservation_id: int, dane: dict, x_user: str = Header(default="anonymous")):
    if not dane or not set(dane) <= {"seat_id", "email"}:
        raise HTTPException(status_code=400, detail="Podaj seat_id i/lub email")

    if "seat_id" in dane and not isinstance(dane["seat_id"], int):
        raise HTTPException(status_code=400, detail="Pole seat_id musi być liczbą całkowitą")

    if "email" in dane and (
        not isinstance(dane["email"], str) or "@" not in dane["email"] or "." not in dane["email"]
    ):
        raise HTTPException(status_code=400, detail="Niepoprawny format adresu e-mail")

    with get_conn() as conn:
        stara = conn.execute(
            "SELECT id, seat_id, email FROM reservations WHERE id = %s", (reservation_id,)
        ).fetchone()
        if stara is None:
            raise HTTPException(status_code=404, detail="Rezerwacja o podanym ID nie istnieje")

        nowe_miejsce = dane.get("seat_id", stara["seat_id"])
        nowy_email = dane.get("email", stara["email"])

        if not conn.execute("SELECT 1 FROM seats WHERE id = %s", (nowe_miejsce,)).fetchone():
            raise HTTPException(status_code=404, detail="Miejsce o podanym ID nie istnieje")

        try:
            nowa = conn.execute(
                "UPDATE reservations SET seat_id = %s, email = %s WHERE id = %s "
                "RETURNING id, seat_id, email, created_at",
                (nowe_miejsce, nowy_email, reservation_id),
            ).fetchone()
        except UniqueViolation:
            raise HTTPException(status_code=409, detail="To miejsce jest już zarezerwowane")

        zapisz_historie(
            conn, reservation_id, "updated", x_user,
            old={"seat_id": stara["seat_id"], "email": stara["email"]},
            new={"seat_id": nowa["seat_id"], "email": nowa["email"]},
        )

    clear_seats_cache()
    return nowa

@app.get("/reservations/{reservation_id}/history")
def historia_rezerwacji(reservation_id: int):
    with get_conn() as conn:
        wpisy = conn.execute(
            "SELECT id, action, changed_by, changed_at, old_data, new_data "
            "FROM reservation_history WHERE reservation_id = %s ORDER BY id",
            (reservation_id,),
        ).fetchall()
    if not wpisy:
        raise HTTPException(status_code=404, detail="Brak historii dla rezerwacji o podanym ID")
    return wpisy

@app.get("/alerts")
def pokaz_alerty(limit: int = 50):
    if limit < 1 or limit > 500:
        raise HTTPException(status_code=400, detail="Parametr limit musi być z zakresu 1-500")
    with get_conn() as conn:
        return conn.execute(
            "SELECT id, rule, email, message, created_at "
            "FROM alerts ORDER BY id DESC LIMIT %s",
            (limit,),
        ).fetchall()


@app.get("/health")
def health():
    try:
        with get_conn() as conn:
            conn.execute("SELECT 1")
    except Exception:
        raise HTTPException(503, "Database unavailable")
    return {"status": "ok"}