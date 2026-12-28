# -*- coding: utf-8 -*-
"""Endpoint HTTPS serverless para Vercel compatible con Alexa Skills Kit (Provision your own)."""

from http.server import BaseHTTPRequestHandler
import json
import logging
import os
from pathlib import Path
import sys
from typing import Any, Dict, Optional, Tuple

LAMBDA_DIR = Path(__file__).resolve().parent.parent / "lambda"
if str(LAMBDA_DIR) not in sys.path:
    sys.path.insert(0, str(LAMBDA_DIR))

import lambda_function  # noqa: E402

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)


def _extract_application_id(event: Dict[str, Any]) -> Optional[str]:
    """Obtiene el applicationId de Alexa desde session o context.System."""
    session = event.get("session")
    if isinstance(session, dict):
        app = session.get("application")
        if isinstance(app, dict):
            app_id = app.get("applicationId")
            if isinstance(app_id, str) and app_id.strip():
                return app_id.strip()

    context = event.get("context")
    if isinstance(context, dict):
        system = context.get("System")
        if isinstance(system, dict):
            app = system.get("application")
            if isinstance(app, dict):
                app_id = app.get("applicationId")
                if isinstance(app_id, str) and app_id.strip():
                    return app_id.strip()

    return None


def process_alexa_http_post(body_bytes: bytes) -> Tuple[int, Dict[str, Any]]:
    """Valida el cuerpo JSON recibido por HTTP POST y delega a lambda_handler."""
    if not body_bytes:
        return 400, {"error": "Empty request body"}

    try:
        event = json.loads(body_bytes.decode("utf-8"))
    except (UnicodeDecodeError, ValueError):
        return 400, {"error": "Invalid JSON body"}

    if not isinstance(event, dict):
        return 400, {"error": "JSON payload must be an object"}

    expected_skill_id = os.environ.get("ALEXA_SKILL_ID", "").strip()
    if expected_skill_id:
        incoming_skill_id = _extract_application_id(event)
        if incoming_skill_id != expected_skill_id:
            logger.warning("Solicitud rechazada: applicationId no coincide.")
            return 403, {"error": "Invalid Alexa Skill ID"}

    try:
        response_dict = lambda_function.lambda_handler(event, None)
        if not isinstance(response_dict, dict):
            logger.error("lambda_handler no devolvió un dict válido.")
            return 500, {"error": "Invalid handler response"}
        return 200, response_dict
    except Exception:
        logger.exception("Error inesperado procesando la solicitud de Alexa.")
        return 500, {"error": "Internal server error"}


class handler(BaseHTTPRequestHandler):
    """Handler HTTP compatible con Vercel Python Serverless Functions."""

    def _send_json(self, status_code: int, payload: Dict[str, Any]) -> None:
        encoded = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status_code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(encoded)))
        self.end_headers()
        self.wfile.write(encoded)

    def do_GET(self) -> None:
        self._send_json(
            200,
            {"status": "ok", "skill": "Asistente Gemini (es-MX)"},
        )

    def do_POST(self) -> None:
        raw_length = self.headers.get("Content-Length", "0")
        try:
            content_length = int(raw_length)
        except ValueError:
            self._send_json(400, {"error": "Invalid Content-Length header"})
            return

        if content_length < 0:
            self._send_json(400, {"error": "Invalid Content-Length header"})
            return

        body_bytes = self.rfile.read(content_length) if content_length > 0 else b""
        status_code, payload = process_alexa_http_post(body_bytes)
        self._send_json(status_code, payload)
