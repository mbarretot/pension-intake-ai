import base64

import pytest

from tramites import api
from tramites.domain import TramiteError, TramiteNoEncontrado


class _Svc:
    def __init__(self):
        self.calls = []

    def registrar(self, **kw):
        self.calls.append(kw)
        return type("T", (), {"id": "abc123def456", "estado": "RECIBIDO"})()

    def registrar_decision(self, tid, decision, comentario, analista):
        self.calls.append((tid, decision, comentario, analista))
        return type("T", (), {"id": tid, "estado": decision})()


def test_registrar_maps_json_body_to_command():
    svc = _Svc()
    out = api.registrar(svc, {"solicitante": "Ana", "email": "a@b.co",
                              "documento_base64": base64.b64encode(b"hola").decode()})
    assert out == {"id": "abc123def456", "estado": "RECIBIDO"}
    assert svc.calls[0]["contenido"] == b"hola" and svc.calls[0]["nombre_archivo"] == "documento.txt"


def test_decidir_prefers_authenticated_identity_over_body():
    svc = _Svc()
    api.decidir(svc, "abc123def456", {"decision": "APROBADO", "analista": "spoof"}, analista="ana@corp")
    assert svc.calls[0][3] == "ana@corp"


@pytest.mark.parametrize("exc,status", [(TramiteNoEncontrado("x"), 404), (TramiteError("x"), 400),
                                        (KeyError("email"), 400), (ValueError("x"), 400)])
def test_error_status(exc, status):
    assert api.error_status(exc) == status


def test_error_status_lets_unexpected_errors_bubble():
    assert api.error_status(RuntimeError("boom")) is None
