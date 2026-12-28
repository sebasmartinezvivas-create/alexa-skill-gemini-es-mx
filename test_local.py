# -*- coding: utf-8 -*-
"""Pruebas locales para la Alexa Skill con Google Gemini (es-MX)."""

import argparse
import json
import os
from pathlib import Path
import re
import sys
import time
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock, patch

import requests

# Garantiza salida UTF-8 legible en consolas Windows.
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

ROOT_DIR = Path(__file__).resolve().parent
LAMBDA_DIR = ROOT_DIR / "lambda"
API_DIR = ROOT_DIR / "api"
# Nota: "lambda" es palabra reservada en Python, por eso se agrega al sys.path.
sys.path.insert(0, str(LAMBDA_DIR))
sys.path.insert(0, str(API_DIR))

import lambda_function  # noqa: E402
import alexa as vercel_alexa  # noqa: E402


def build_base_event(
    request: Dict[str, Any],
    session_attributes: Optional[Dict[str, Any]] = None,
    is_new: bool = False,
) -> Dict[str, Any]:
    """Construye un evento Alexa Skills Kit v1.0 válido para pruebas locales."""
    return {
        "version": "1.0",
        "session": {
            "new": is_new,
            "sessionId": "amzn1.echo-api.session.local-test-0001",
            "application": {
                "applicationId": "amzn1.ask.skill.local-test-0001",
            },
            "attributes": session_attributes if session_attributes is not None else {},
            "user": {
                "userId": "amzn1.ask.account.LOCALTESTUSER",
            },
        },
        "context": {
            "System": {
                "application": {
                    "applicationId": "amzn1.ask.skill.local-test-0001",
                },
                "user": {
                    "userId": "amzn1.ask.account.LOCALTESTUSER",
                },
                "device": {
                    "deviceId": "amzn1.ask.device.LOCALTESTDEVICE",
                    "supportedInterfaces": {},
                },
                "apiEndpoint": "https://api.amazonalexa.com",
                "apiAccessToken": "local-test-token",
            }
        },
        "request": request,
    }


def make_launch_request() -> Dict[str, Any]:
    return build_base_event(
        request={
            "type": "LaunchRequest",
            "requestId": "amzn1.echo-api.request.launch-001",
            "timestamp": "2026-12-27T22:00:00Z",
            "locale": "es-MX",
        },
        session_attributes={},
        is_new=True,
    )


def make_chat_intent_request(
    query: str,
    session_attributes: Optional[Dict[str, Any]] = None,
    request_num: int = 1,
) -> Dict[str, Any]:
    return build_base_event(
        request={
            "type": "IntentRequest",
            "requestId": f"amzn1.echo-api.request.chat-{request_num:03d}",
            "timestamp": "2026-12-27T22:00:05Z",
            "locale": "es-MX",
            "intent": {
                "name": "ChatIntent",
                "confirmationStatus": "NONE",
                "slots": {
                    "query": {
                        "name": "query",
                        "value": query,
                        "confirmationStatus": "NONE",
                    }
                },
            },
        },
        session_attributes=session_attributes,
        is_new=False,
    )


def make_standard_intent_request(
    intent_name: str,
    session_attributes: Optional[Dict[str, Any]] = None,
    extra_intent_fields: Optional[Dict[str, Any]] = None,
) -> Dict[str, Any]:
    intent = {
        "name": intent_name,
        "confirmationStatus": "NONE",
    }  # type: Dict[str, Any]
    if extra_intent_fields:
        intent.update(extra_intent_fields)
    return build_base_event(
        request={
            "type": "IntentRequest",
            "requestId": f"amzn1.echo-api.request.{intent_name.lower()}-001",
            "timestamp": "2026-12-27T22:00:10Z",
            "locale": "es-MX",
            "intent": intent,
        },
        session_attributes=session_attributes,
        is_new=False,
    )


def get_ssml(response: Dict[str, Any]) -> str:
    return response["response"]["outputSpeech"]["ssml"]


def get_reprompt_ssml(response: Dict[str, Any]) -> str:
    return response["response"]["reprompt"]["outputSpeech"]["ssml"]


def assert_valid_ssml_tags(ssml: str) -> None:
    assert ssml.startswith("<speak>") and ssml.endswith("</speak>"), f"SSML inválido: {ssml}"
    inner = ssml[len("<speak>") : -len("</speak>")]
    assert "<" not in inner and ">" not in inner, f"Etiquetas o '<' '>' sin escapar en SSML: {ssml}"


def mock_gemini_response(text: str, status_code: int = 200) -> MagicMock:
    mock_resp = MagicMock()
    mock_resp.status_code = status_code
    mock_resp.text = json.dumps({"candidates": [{"content": {"parts": [{"text": text}]}}]})
    mock_resp.json.return_value = {
        "candidates": [
            {
                "content": {
                    "parts": [
                        {"text": "razonamiento interno oculto", "thought": True},
                        {"text": text},
                    ]
                },
                "finishReason": "STOP",
            }
        ]
    }
    return mock_resp


def test_json_manifests() -> None:
    print("1. Validando skill.json e interactionModels/custom/es-MX.json...")
    skill_path = ROOT_DIR / "skill.json"
    model_path = ROOT_DIR / "interactionModels" / "custom" / "es-MX.json"

    skill = json.loads(skill_path.read_text(encoding="utf-8"))
    manifest = skill["manifest"]
    assert manifest["manifestVersion"] == "1.0"
    assert "custom" in manifest["apis"]
    assert "endpoint" not in manifest["apis"]["custom"], (
        "No debe incluirse un endpoint ARN ficticio en skill.json para Alexa-hosted."
    )
    assert "es-MX" in manifest["publishingInformation"]["locales"]

    model = json.loads(model_path.read_text(encoding="utf-8"))
    lang_model = model["interactionModel"]["languageModel"]
    assert lang_model["invocationName"] == "mi asistente"
    assert lang_model["modelConfiguration"]["fallbackIntentSensitivity"]["level"] in (
        "LOW",
        "MEDIUM",
        "HIGH",
    )

    intents_by_name = {item["name"]: item for item in lang_model["intents"]}
    required_intents = {
        "AMAZON.CancelIntent",
        "AMAZON.HelpIntent",
        "AMAZON.StopIntent",
        "AMAZON.FallbackIntent",
        "AMAZON.NavigateHomeIntent",
        "ChatIntent",
    }
    missing = required_intents - set(intents_by_name.keys())
    assert not missing, f"Faltan intents obligatorios: {missing}"

    chat_intent = intents_by_name["ChatIntent"]
    slots = {slot["name"]: slot["type"] for slot in chat_intent["slots"]}
    assert slots.get("query") == "AMAZON.SearchQuery"

    samples = chat_intent["samples"]
    assert len(samples) >= 8
    bad_punct_re = re.compile(r"[?!.,;:]")
    for sample in samples:
        assert "{query}" in sample, f"Sample sin slot {{query}}: {sample}"
        assert sample.strip() != "{query}", (
            "AMAZON.SearchQuery no puede ir aislado sin frase portadora en Alexa."
        )
        assert not bad_punct_re.search(sample), (
            f"Signo de puntuación no permitido en sample utterance: {sample}"
        )
    print("   OK: JSON válido y compatible con Alexa Developer Console.")


def test_clean_for_alexa_speech() -> None:
    print("2. Probando limpieza Markdown/URLs/emojis y escape SSML...")
    dirty = (
        "# Título\n"
        "Aquí tienes **café & té** con _leche_ y ~~azúcar~~.\n"
        "- Opción 1: ver [guía](https://ejemplo.com/cafe)\n"
        "2. Más info en https://google.com y www.ejemplo.mx\n"
        "```python\nprint('hola')\n```\n"
        "Comparación: 2 < 5 > 1 ☕🚀 `codigo`."
    )
    cleaned = lambda_function.clean_for_alexa_speech(dirty)
    assert_valid_ssml_tags(f"<speak>{cleaned}</speak>")
    for forbidden in ("#", "**", "~~", "```", "`", "https://", "www.", "☕", "🚀", "[guía]"):
        assert forbidden not in cleaned, f"Texto aún contiene '{forbidden}': {cleaned}"
    assert "café &amp; té" in cleaned, f"No se escapó '&' correctamente: {cleaned}"
    assert "2 &lt; 5 &gt; 1" in cleaned, f"No se escaparon '<' y '>': {cleaned}"
    assert "guía" in cleaned, f"Se perdió el texto visible del enlace Markdown: {cleaned}"
    print(f"   OK: salida limpia -> {cleaned}")


def test_launch_and_standard_intents() -> None:
    print("3. Probando LaunchRequest, HelpIntent y Stop/Cancel/NavigateHomeIntent...")
    launch_resp = lambda_function.lambda_handler(make_launch_request(), None)
    assert_valid_ssml_tags(get_ssml(launch_resp))
    assert launch_resp["response"]["shouldEndSession"] is False
    assert_valid_ssml_tags(get_reprompt_ssml(launch_resp))
    assert launch_resp["sessionAttributes"]["chat_history"] == []

    help_resp = lambda_function.lambda_handler(
        make_standard_intent_request("AMAZON.HelpIntent", session_attributes={}), None
    )
    assert_valid_ssml_tags(get_ssml(help_resp))
    assert help_resp["response"]["shouldEndSession"] is False

    for closing_intent in (
        "AMAZON.StopIntent",
        "AMAZON.CancelIntent",
        "AMAZON.NavigateHomeIntent",
    ):
        stop_resp = lambda_function.lambda_handler(
            make_standard_intent_request(closing_intent, session_attributes={}), None
        )
        assert_valid_ssml_tags(get_ssml(stop_resp))
        assert stop_resp["response"]["shouldEndSession"] is True, (
            f"{closing_intent} debe cerrar la sesión."
        )
    print("   OK: ciclo de vida básico validado.")


def test_chat_intent_mock() -> None:
    print("4. Probando ChatIntent multi-turno y límite de 6 turnos (modo --mock)...")
    captured_calls = []  # type: List[Dict[str, Any]]

    def fake_post(url: str, headers: Dict[str, str], json: Dict[str, Any], timeout: float):
        captured_calls.append({"url": url, "headers": headers, "json": json, "timeout": timeout})
        idx = len(captured_calls)
        return mock_gemini_response(
            f"**Respuesta {idx}**: todo & bien <ok> 🚀 https://ejemplo.com"
        )

    env_patch = {
        "GOOGLE_API_KEY": "fake-test-api-key-123456",
        "GEMINI_MODEL": "gemini-3.5-flash-lite",
    }
    session_attrs = {}  # type: Dict[str, Any]

    with patch.dict(os.environ, env_patch, clear=False), patch.object(
        lambda_function.requests, "post", side_effect=fake_post
    ):
        # Ejecuta 8 turnos para verificar el recorte estricto a 6 turnos (12 entradas).
        for turn in range(1, 9):
            event = make_chat_intent_request(
                query=f"pregunta número {turn}",
                session_attributes=session_attrs,
                request_num=turn,
            )
            resp = lambda_function.lambda_handler(event, None)
            assert resp["response"]["shouldEndSession"] is False
            ssml = get_ssml(resp)
            assert_valid_ssml_tags(ssml)
            assert "razonamiento interno oculto" not in ssml
            assert "todo &amp; bien &lt;ok&gt;" in ssml
            assert "**" not in ssml and "🚀" not in ssml and "https://" not in ssml
            session_attrs = resp["sessionAttributes"]

    assert len(session_attrs["chat_history"]) == 12, (
        f"Se esperaban 12 mensajes (6 turnos), se obtuvieron {len(session_attrs['chat_history'])}"
    )

    first_call = captured_calls[0]
    assert first_call["url"].endswith("/v1beta/models/gemini-3.5-flash-lite:generateContent")
    assert first_call["headers"]["x-goog-api-key"] == "fake-test-api-key-123456"
    assert first_call["timeout"] == 6.5
    assert "systemInstruction" in first_call["json"]
    assert first_call["json"]["generationConfig"]["thinkingConfig"]["thinkingLevel"] == "minimal"

    # Verifica que el turno 8 envió exactamente los 6 turnos previos (12) + la pregunta actual (1) = 13.
    last_contents = captured_calls[-1]["json"]["contents"]
    assert len(last_contents) == 13, f"Esperados 13 mensajes en contents, got {len(last_contents)}"
    print("   OK: endpoint, headers, timeout 6.5s, thinkingLevel=minimal e historial de 6 turnos validados.")


def test_fallback_and_errors_mock() -> None:
    print("5. Probando FallbackIntent, API key faltante y timeout...")
    # Fallback sin texto adjunto (comportamiento estándar de Echo).
    fb_empty = lambda_function.lambda_handler(
        make_standard_intent_request("AMAZON.FallbackIntent", session_attributes={}), None
    )
    assert_valid_ssml_tags(get_ssml(fb_empty))
    assert fb_empty["response"]["shouldEndSession"] is False

    env_patch = {"GOOGLE_API_KEY": "fake-test-api-key-123456", "GEMINI_MODEL": "gemini-3.5-flash-lite"}
    with patch.dict(os.environ, env_patch, clear=False), patch.object(
        lambda_function.requests,
        "post",
        return_value=mock_gemini_response("Entendí tu pregunta desde fallback."),
    ):
        fb_with_text = lambda_function.lambda_handler(
            make_standard_intent_request(
                "AMAZON.FallbackIntent",
                session_attributes={},
                extra_intent_fields={
                    "slots": {
                        "query": {
                            "name": "query",
                            "value": "cuál es la capital de México",
                            "confirmationStatus": "NONE",
                        }
                    }
                },
            ),
            None,
        )
        assert "Entendí tu pregunta desde fallback." in get_ssml(fb_with_text)
        assert fb_with_text["response"]["shouldEndSession"] is False

    # Error por API key faltante.
    with patch.dict(os.environ, {"GOOGLE_API_KEY": ""}, clear=False):
        no_key_resp = lambda_function.lambda_handler(
            make_chat_intent_request("qué es la gravedad", session_attributes={}), None
        )
        ssml = get_ssml(no_key_resp)
        assert_valid_ssml_tags(ssml)
        assert "GOOGLE_API_KEY" in ssml
        assert no_key_resp["response"]["shouldEndSession"] is False

    # Error por Timeout.
    with patch.dict(os.environ, env_patch, clear=False), patch.object(
        lambda_function.requests,
        "post",
        side_effect=requests.exceptions.Timeout("simulated timeout"),
    ):
        timeout_resp = lambda_function.lambda_handler(
            make_chat_intent_request("explícame la relatividad", session_attributes={}), None
        )
        ssml = get_ssml(timeout_resp)
        assert_valid_ssml_tags(ssml)
        assert "tardó demasiado" in ssml
        assert timeout_resp["response"]["shouldEndSession"] is False

    print("   OK: FallbackIntent y manejo de errores validados.")


def run_live_test() -> None:
    print("4. Ejecutando prueba EN VIVO (--live) contra la API de Gemini...")
    api_key = os.environ.get("GOOGLE_API_KEY", "").strip()
    if not api_key:
        raise RuntimeError(
            "No se encontró GOOGLE_API_KEY. Configúrala en lambda/.env o en tu entorno antes de usar --live."
        )

    launch_resp = lambda_function.lambda_handler(make_launch_request(), None)
    print(f"   LaunchRequest -> {get_ssml(launch_resp)}")
    session_attrs = launch_resp.get("sessionAttributes", {})

    queries = [
        "qué es un agujero negro en pocas palabras",
        "y qué tan cerca está el más cercano de la Tierra",
    ]
    for idx, query in enumerate(queries, start=1):
        start = time.perf_counter()
        resp = lambda_function.lambda_handler(
            make_chat_intent_request(query, session_attributes=session_attrs, request_num=idx),
            None,
        )
        elapsed = time.perf_counter() - start
        ssml = get_ssml(resp)
        assert_valid_ssml_tags(ssml)
        assert resp["response"]["shouldEndSession"] is False
        session_attrs = resp.get("sessionAttributes", {})
        print(f"   Turno {idx} ({elapsed:.2f}s) [{query}] -> {ssml}")


def test_vercel_handler() -> None:
    print("6. Probando endpoint HTTPS de Vercel (api/alexa.py, vercel.json, requirements.txt)...")
    assert (ROOT_DIR / "requirements.txt").exists(), "Falta requirements.txt en la raíz para Vercel."
    vercel_cfg = json.loads((ROOT_DIR / "vercel.json").read_text(encoding="utf-8"))
    func_cfg = vercel_cfg["functions"]["api/alexa.py"]
    assert func_cfg["maxDuration"] == 10
    assert func_cfg["includeFiles"] == "lambda/**"

    # LaunchRequest vía process_alexa_http_post.
    launch_bytes = json.dumps(make_launch_request()).encode("utf-8")
    status, payload = vercel_alexa.process_alexa_http_post(launch_bytes)
    assert status == 200, f"Esperado 200 en LaunchRequest, got {status}: {payload}"
    assert_valid_ssml_tags(get_ssml(payload))

    # ChatIntent en modo mock vía process_alexa_http_post.
    env_patch = {"GOOGLE_API_KEY": "fake-test-api-key-123456", "GEMINI_MODEL": "gemini-3.5-flash-lite"}
    chat_bytes = json.dumps(make_chat_intent_request("qué es el sol", session_attributes={})).encode("utf-8")
    with patch.dict(os.environ, env_patch, clear=False), patch.object(
        lambda_function.requests,
        "post",
        return_value=mock_gemini_response("El Sol es **nuestra estrella** ☀️."),
    ):
        status, payload = vercel_alexa.process_alexa_http_post(chat_bytes)
        assert status == 200, f"Esperado 200 en ChatIntent, got {status}: {payload}"
        ssml = get_ssml(payload)
        assert_valid_ssml_tags(ssml)
        assert "**" not in ssml and "☀️" not in ssml
        assert "nuestra estrella" in ssml

    # JSON inválido -> 400.
    status, _ = vercel_alexa.process_alexa_http_post(b"{no valido")
    assert status == 400, f"Esperado 400 para JSON inválido, got {status}"

    # Cuerpo vacío -> 400.
    status, _ = vercel_alexa.process_alexa_http_post(b"")
    assert status == 400, f"Esperado 400 para cuerpo vacío, got {status}"

    # Validación opcional de ALEXA_SKILL_ID.
    with patch.dict(os.environ, {"ALEXA_SKILL_ID": "amzn1.ask.skill.otra-skill"}, clear=False):
        status, _ = vercel_alexa.process_alexa_http_post(launch_bytes)
        assert status == 403, f"Esperado 403 para ALEXA_SKILL_ID distinto, got {status}"

    with patch.dict(os.environ, {"ALEXA_SKILL_ID": "amzn1.ask.skill.local-test-0001"}, clear=False):
        status, _ = vercel_alexa.process_alexa_http_post(launch_bytes)
        assert status == 200, f"Esperado 200 para ALEXA_SKILL_ID coincidente, got {status}"

    print("   OK: api/alexa.py, vercel.json y validaciones HTTP correctas.")


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Prueba local de la Alexa Skill con Google Gemini (es-MX)."
    )
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument(
        "--mock",
        action="store_true",
        help="Ejecuta pruebas simuladas sin llamar a la API real de Gemini.",
    )
    mode.add_argument(
        "--live",
        action="store_true",
        help="Ejecuta LaunchRequest y ChatIntent contra la API real usando lambda/.env.",
    )
    args = parser.parse_args()

    use_live = args.live
    if not args.mock and not args.live:
        use_live = False  # Por defecto seguro: modo simulado.

    test_json_manifests()
    test_clean_for_alexa_speech()
    test_launch_and_standard_intents()

    if use_live:
        run_live_test()
    else:
        test_chat_intent_mock()
        test_fallback_and_errors_mock()
        test_vercel_handler()

    print("\nTODAS LAS PRUEBAS PASARON CORRECTAMENTE.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
