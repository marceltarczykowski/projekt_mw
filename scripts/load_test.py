import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
import time
import urllib.error
import urllib.request


def wyslij_zapytanie(url: str, timeout: float):
    start = time.perf_counter()
    try:
        with urllib.request.urlopen(url, timeout=timeout) as resp:
            resp.read()
            czas = time.perf_counter() - start
            return resp.status, resp.headers.get("X-Backend-Instance", "brak"), czas
    except urllib.error.HTTPError as e:
        czas = time.perf_counter() - start
        return e.code, e.headers.get("X-Backend-Instance", "brak"), czas
    except Exception:
        czas = time.perf_counter() - start
        return "ERROR", "brak", czas


def main():
    parser = argparse.ArgumentParser(description="Prosty test obciążeniowy backendu przez Nginx")
    parser.add_argument("--url", default="http://localhost:8000/events/1/seats", help="Docelowy URL")
    parser.add_argument("-n", "--requests", type=int, default=300, help="Liczba zapytań")
    parser.add_argument("-c", "--concurrency", type=int, default=10, help="Liczba równoległych wątków")
    parser.add_argument("--timeout", type=float, default=5.0, help="Timeout pojedynczego zapytania (s)")
    args = parser.parse_args()

    t0 = time.perf_counter()
    with ThreadPoolExecutor(max_workers=args.concurrency) as pool:
        wyniki = list(pool.map(lambda _: wyslij_zapytanie(args.url, args.timeout), range(args.requests)))
    calkowity_czas = time.perf_counter() - t0

    statusy = Counter(status for status, _, _ in wyniki)
    instancje = Counter(inst for _, inst, _ in wyniki)
    czasy = [czas for _, _, czas in wyniki]

    print(f"URL:            {args.url}")
    print(f"Zapytania:      {args.requests} (równoległość: {args.concurrency})")
    print(f"Czas całkowity: {calkowity_czas:.2f} s ({args.requests / calkowity_czas:.1f} req/s)")
    print(f"Czasy odp.:     min={min(czasy)*1000:.1f} ms, śr={sum(czasy)/len(czasy)*1000:.1f} ms, max={max(czasy)*1000:.1f} ms")
    print("Kody statusu:")
    for kod, liczba in sorted(statusy.items(), key=lambda x: str(x[0])):
        print(f"  {kod}: {liczba}")
    print("Rozkład po instancjach backendu (X-Backend-Instance):")
    for inst, liczba in instancje.most_common():
        procent = (liczba / args.requests) * 100
        print(f"  {inst}: {liczba} ({procent:.1f}%)")


if __name__ == "__main__":
    main()
