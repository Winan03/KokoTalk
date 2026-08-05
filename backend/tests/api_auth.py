"""Prueba de la API de autenticación y endpoints protegidos (Fase 2)."""
import json
import sys
import urllib.request
from datetime import datetime

BASE = "http://127.0.0.1:8000"
EMAIL = f"juan-{datetime.utcnow().strftime('%H%M%S')}@example.com"
PASSWORD = "SuperSecret123"


def http(method, path, body=None, token=None):
    url = BASE + path
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("Content-Type", "application/json")
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        return e.code, json.loads(e.read().decode())


def main():
    # Registrar
    status, body = http("POST", "/auth/register", {"email": EMAIL, "password": PASSWORD})
    print(f"POST /auth/register -> {status} | user_id={body.get('user_id', '?')[:8]}...")
    assert status == 201 and body.get("token"), "register falló"
    token = body["token"]

    # Registrar duplicado -> 409
    status, body = http("POST", "/auth/register", {"email": EMAIL, "password": PASSWORD})
    print(f"POST /auth/register duplicado -> {status}")
    assert status == 409

    # Login ok
    status, body = http("POST", "/auth/login", {"email": EMAIL, "password": PASSWORD})
    print(f"POST /auth/login -> {status}")
    assert status == 200 and body.get("token")

    # Login mal -> 401
    status, body = http("POST", "/auth/login", {"email": EMAIL, "password": "nope"})
    print(f"POST /auth/login mal -> {status}")
    assert status == 401

    # GET /scenarios (público)
    status, body = http("GET", "/scenarios")
    print(f"GET /scenarios -> {status} | {len(body)} escenarios")
    assert status == 200 and len(body) >= 1

    # GET /users/me/sessions sin token -> 401
    status, body = http("GET", "/users/me/sessions")
    print(f"GET /users/me/sessions sin token -> {status}")
    assert status == 401

    # GET /users/me/sessions con token -> 200 []
    status, body = http("GET", "/users/me/sessions", token=token)
    print(f"GET /users/me/sessions con token -> {status} | {body}")
    assert status == 200

    # GET /users/me/errors -> 200 []
    status, body = http("GET", "/users/me/errors", token=token)
    print(f"GET /users/me/errors -> {status} | {body}")
    assert status == 200

    print("\nAUTH API: RESULTADO OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
