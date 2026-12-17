import threading

from django.db import connection


def run_concurrently(*fns):
    """Run callables in distinct threads (distinct DB connections), released together by a barrier."""
    barrier = threading.Barrier(len(fns))
    results = [None] * len(fns)

    def wrap(i, fn):
        try:
            barrier.wait()
            results[i] = fn()
        except Exception as exc:  # collected for assertions
            results[i] = exc
        finally:
            connection.close()

    threads = [threading.Thread(target=wrap, args=(i, fn)) for i, fn in enumerate(fns)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=60)
    return results


def quote(c, groups):
    return c.post("/api/v1/checkout/quote", {"groups": groups}, format="json")


def confirm(c, q, key):
    return c.post("/api/v1/checkout/confirm", {"quote_id": q["quote_id"], "cart_version": q["cart_version"]},
                  format="json", HTTP_IDEMPOTENCY_KEY=key)
