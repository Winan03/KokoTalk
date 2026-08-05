"""Integración: endpoint de material propio (SPEC 11.3) + RAG."""
import io
import json
import sys
import urllib.request
import uuid
from datetime import datetime
from urllib.error import HTTPError

from pptx import Presentation

BASE = "http://127.0.0.1:8000"


def make_pptx_bytes() -> bytes:
    prs = Presentation()
    slide = prs.slides.add_slide(prs.slide_layouts[1])
    slide.shapes.title.text = "Work Vocabulary"
    slide.placeholders[1].text = (
        "resume cover letter interview salary negotiate "
        "I want to negotiate my salary after the interview."
    )
    buf = io.BytesIO()
    prs.save(buf)
    return buf.getvalue()


def register():
    email = f"mat-{datetime.utcnow().strftime('%H%M%S')}-{uuid.uuid4().hex[:4]}@example.com"
    req = urllib.request.Request(
        f"{BASE}/auth/register",
        data=json.dumps({"email": email, "password": "pass1234"}).encode(),
        method="POST",
        headers={"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())["token"]


def upload(token, filename, data, content_type):
    boundary = "----kokotalk" + uuid.uuid4().hex
    body = (
        f"--{boundary}\r\n"
        f'Content-Disposition: form-data; name="file"; filename="{filename}"\r\n'
        f"Content-Type: {content_type}\r\n\r\n"
    ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
    req = urllib.request.Request(
        f"{BASE}/users/me/materials",
        data=body,
        method="POST",
        headers={
            "Authorization": f"Bearer {token}",
            "Content-Type": f"multipart/form-data; boundary={boundary}",
        },
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status, json.loads(resp.read().decode())
    except HTTPError as e:
        return e.code, json.loads(e.read().decode())


def list_materials(token):
    req = urllib.request.Request(
        f"{BASE}/users/me/materials",
        headers={"Authorization": f"Bearer {token}"},
    )
    with urllib.request.urlopen(req) as resp:
        return json.loads(resp.read().decode())


def delete_material(token, material_id):
    req = urllib.request.Request(
        f"{BASE}/users/me/materials/{material_id}",
        method="DELETE",
        headers={"Authorization": f"Bearer {token}"},
    )
    try:
        with urllib.request.urlopen(req) as resp:
            return resp.status
    except HTTPError as e:
        return e.code


def main():
    token = register()
    print("Usuario registrado")

    data = make_pptx_bytes()
    status, body = upload(token, "vocab.pptx", data, "application/vnd.openxmlformats-officedocument.presentationml.presentation")
    print(f"POST material -> {status} | {body}")
    assert status == 201 and body["chunks"] >= 1, "subida falló"
    material_id = body["id"]

    materials = list_materials(token)
    print(f"GET materials -> {len(materials)} material(es)")
    assert len(materials) == 1 and materials[0]["filename"] == "vocab.pptx"

    # Duplicado -> 409
    status2, _ = upload(token, "vocab.pptx", data, "application/vnd.openxmlformats-officedocument.presentationml.presentation")
    print(f"POST duplicado -> {status2}")
    assert status2 == 409

    # Borrar -> 204
    status3 = delete_material(token, material_id)
    print(f"DELETE material -> {status3}")
    assert status3 == 204

    print("\nRESULTADO: OK")
    return 0


if __name__ == "__main__":
    sys.exit(main())
