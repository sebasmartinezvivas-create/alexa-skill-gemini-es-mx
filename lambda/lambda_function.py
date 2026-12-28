# -*- coding: utf-8 -*-
"""Backend AWS Lambda (Alexa-hosted, Python 3.8+) para conectar Alexa con Google Gemini."""

import html
import logging
import os
from pathlib import Path
import re
from typing import Any, Dict, List, Optional, Tuple

from ask_sdk_core.dispatch_components import AbstractExceptionHandler
from ask_sdk_core.dispatch_components import AbstractRequestHandler
from ask_sdk_core.handler_input import HandlerInput
from ask_sdk_core.skill_builder import SkillBuilder
import ask_sdk_core.utils as ask_utils
from ask_sdk_model import Response
from dotenv import load_dotenv
import requests

# Carga variables locales desde lambda/.env (si existe) sin sobrescribir entorno.
load_dotenv(dotenv_path=Path(__file__).resolve().parent / ".env", override=False)

logger = logging.getLogger(__name__)
logger.setLevel(logging.INFO)

GEMINI_API_URL_TEMPLATE = (
    "https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
)
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
GEMINI_TIMEOUT_SECONDS = 6.5  # Alexa corta la solicitud alrededor de los 8 segundos.
MAX_HISTORY_TURNS = 6  # Últimos 6 turnos (12 mensajes: usuario + modelo).
MAX_SPEECH_CHARS = 700

SYSTEM_INSTRUCTION = (
    "Eres un asistente de voz amable, claro y conciso que responde en español de México natural. "
    "Tus respuestas serán leídas en voz alta por un dispositivo Amazon Echo, por lo que debes "
    "responder siempre en máximo 2 a 3 oraciones cortas y directas. "
    "Usa únicamente texto plano: no uses Markdown, asteriscos, guiones bajos, numerales, "
    "listas con viñetas, bloques de código, enlaces ni emojis."
)

WELCOME_TEXT = (
    "Hola, soy tu asistente con Gemini. ¿Qué te gustaría preguntarme hoy? "
    "Puedes decir, por ejemplo: dime qué es la fotosíntesis, o explícame cómo hacer café."
)
REPROMPT_TEXT = "¿Tienes otra pregunta? Puedes decir dime, qué es, cómo o explícame."
HELP_TEXT = (
    "Puedes hacerme preguntas en español empezando con frases como: "
    "dime, qué es, cómo funciona, por qué o explícame. "
    "Para terminar la conversación solo di: para o cancelar. ¿Qué deseas saber?"
)
GOODBYE_TEXT = "¡Hasta luego! Cuando quieras platicar, solo ábreme de nuevo."
FALLBACK_TEXT = (
    "No alcancé a entender tu pregunta. Intenta decirla empezando con: "
    "dime, qué es, cómo o explícame, seguido de tu duda."
)
EMPTY_QUERY_TEXT = (
    "No escuché tu pregunta. Intenta decir, por ejemplo: dime un dato curioso del espacio."
)
MISSING_KEY_TEXT = (
    "Falta configurar la clave de API de Google Gemini. "
    "Agrégala como GOOGLE_API_KEY en el archivo lambda punto env y vuelve a desplegar la skill."
)

_EMOJI_RE = re.compile(
    "["
    "\U0001F600-\U0001F64F"  # Emoticonos
    "\U0001F300-\U0001F5FF"  # Símbolos y pictogramas
    "\U0001F680-\U0001F6FF"  # Transporte y mapas
    "\U0001F700-\U0001F77F"
    "\U0001F780-\U0001F7FF"
    "\U0001F800-\U0001F8FF"
    "\U0001F900-\U0001F9FF"  # Símbolos suplementarios
    "\U0001FA00-\U0001FA6F"
    "\U0001FA70-\U0001FAFF"
    "\U00002600-\U000027BF"  # Símbolos misceláneos y dingbats
    "\U0000FE0E-\U0000FE0F"  # Selectores de variación
    "\U0000200D"             # Zero-width joiner
    "]+",
    flags=re.UNICODE,
)


def _get_api_key() -> str:
    """Obtiene la API key de Gemini desde las variables de entorno."""
    return os.environ.get("GOOGLE_API_KEY", "").strip()


def _get_model() -> str:
    """Obtiene el nombre del modelo Gemini desde las variables de entorno."""
    model = os.environ.get("GEMINI_MODEL", DEFAULT_GEMINI_MODEL).strip()
    return model or DEFAULT_GEMINI_MODEL


def _is_placeholder_key(api_key: str) -> bool:
    """Detecta claves vacías o valores de ejemplo sin reemplazar."""
    if not api_key:
        return True
    lowered = api_key.lower()
    placeholders = ("tu_api_key", "your_api_key", "replace_me", "pon_tu_clave")
    return any(token in lowered for token in placeholders)


def _truncate_at_sentence(text: str, max_chars: int = MAX_SPEECH_CHARS) -> str:
    """Recorta texto largo respetando el límite de una oración cuando es posible."""
    if len(text) <= max_chars:
        return text

    snippet = text[:max_chars]
    last_punct = max(snippet.rfind("."), snippet.rfind("!"), snippet.rfind("?"))
    if last_punct >= int(max_chars * 0.5):
        return snippet[: last_punct + 1].strip()

    last_space = snippet.rfind(" ")
    if last_space > 0:
        return snippet[:last_space].rstrip(" ,;:") + "..."
    return snippet.rstrip() + "..."


def clean_for_alexa_speech(text: str) -> str:
    """Limpia Markdown, URLs y emojis, y escapa caracteres inválidos para SSML."""
    if not text:
        return ""

    # Primero desescapa entidades HTML previas para evitar doble escape al final.
    cleaned = html.unescape(str(text))

    # Elimina bloques de código con triple comilla invertida.
    cleaned = re.sub(r"```[\s\S]*?```", " ", cleaned)

    # Convierte imágenes y enlaces Markdown a su texto visible.
    cleaned = re.sub(r"!\[([^\]]*)\]\([^)]*\)", r"\1", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", cleaned)

    # Elimina URLs directas.
    cleaned = re.sub(r"https?://\S+", "", cleaned)
    cleaned = re.sub(r"www\.\S+", "", cleaned)

    # Elimina reglas horizontales, encabezados, citas y viñetas al inicio de línea.
    cleaned = re.sub(r"(?m)^\s*[-*_]{3,}\s*$", " ", cleaned)
    cleaned = re.sub(r"(?m)^\s{0,3}#{1,6}\s+", "", cleaned)
    cleaned = re.sub(r"(?m)^\s*>\s?", "", cleaned)
    cleaned = re.sub(r"(?m)^\s*(?:[-*+•]|\d+[.)])\s+", "", cleaned)

    # Elimina delimitadores de formato Markdown.
    cleaned = cleaned.replace("`", "")
    cleaned = re.sub(r"(\*\*|__|\*|~~)", "", cleaned)
    cleaned = re.sub(r"(?<!\w)_+|_+(?!\w)", "", cleaned)

    # Elimina emojis y símbolos pictográficos.
    cleaned = _EMOJI_RE.sub("", cleaned)

    # Normaliza saltos de línea y espacios múltiples.
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    cleaned = _truncate_at_sentence(cleaned, MAX_SPEECH_CHARS)

    # Escapa caracteres reservados en XML/SSML.
    cleaned = (
        cleaned.replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )
    return cleaned


def _normalize_history(chat_history: Optional[List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Valida y recorta el historial de sesión al máximo de turnos permitido."""
    if not chat_history or not isinstance(chat_history, list):
        return []

    valid_entries = []  # type: List[Dict[str, Any]]
    for entry in chat_history:
        if not isinstance(entry, dict):
            continue
        role = entry.get("role")
        parts = entry.get("parts")
        if role in ("user", "model") and isinstance(parts, list) and parts:
            valid_entries.append({"role": role, "parts": parts})

    max_entries = MAX_HISTORY_TURNS * 2
    return valid_entries[-max_entries:]


def query_gemini(
    user_query: str, chat_history: Optional[List[Dict[str, Any]]] = None
) -> Tuple[Optional[str], Optional[str]]:
    """Consulta el endpoint REST de Gemini y retorna (respuesta_ssml, mensaje_error)."""
    api_key = _get_api_key()
    if _is_placeholder_key(api_key):
        logger.warning("GOOGLE_API_KEY no configurada.")
        return None, MISSING_KEY_TEXT

    model = _get_model()
    url = GEMINI_API_URL_TEMPLATE.format(model=model)
    headers = {
        "Content-Type": "application/json",
        "x-goog-api-key": api_key,
    }

    contents = _normalize_history(chat_history)
    contents.append({"role": "user", "parts": [{"text": user_query}]})

    lowered_model = model.lower()
    if (
        "helium" in lowered_model
        or "3.5-flash-lite" in lowered_model
        or "3.1-flash-lite" in lowered_model
    ):
        # Usa pensamiento mínimo para responder rápido dentro del límite de 8s de Alexa.
        generation_config = {
            "thinkingConfig": {"thinkingLevel": "minimal"},
        }  # type: Dict[str, Any]
    elif "2.5-flash" in lowered_model:
        # Compatibilidad con modelos legacy 2.5-flash.
        generation_config = {
            "temperature": 0.7,
            "maxOutputTokens": 250,
            "thinkingConfig": {"thinkingBudget": 0},
        }
    else:
        generation_config = {
            "maxOutputTokens": 1024,
        }

    payload = {
        "systemInstruction": {"parts": [{"text": SYSTEM_INSTRUCTION}]},
        "contents": contents,
        "generationConfig": generation_config,
    }

    try:
        response = requests.post(
            url,
            headers=headers,
            json=payload,
            timeout=GEMINI_TIMEOUT_SECONDS,
        )
    except requests.exceptions.Timeout:
        logger.warning("Timeout al consultar Gemini tras %.1fs.", GEMINI_TIMEOUT_SECONDS)
        return (
            None,
            "Gemini tardó demasiado en responder. Por favor, intenta hacer tu pregunta de nuevo.",
        )
    except requests.exceptions.ConnectionError as exc:
        logger.error("Error de conexión con Gemini: %s", exc)
        return (
            None,
            "No pude conectarme con Gemini en este momento. Verifica tu conexión e intenta otra vez.",
        )
    except requests.exceptions.RequestException as exc:
        logger.error("Error HTTP al consultar Gemini: %s", exc)
        return (
            None,
            "Ocurrió un problema de red al consultar a Gemini. Intenta nuevamente en un momento.",
        )

    status = response.status_code
    if status != 200:
        logger.error("Gemini respondió HTTP %s: %s", status, response.text[:300])
        if status in (401, 403):
            return (
                None,
                "La clave de API de Google Gemini no es válida o no tiene permisos. Revísala en lambda punto env.",
            )
        if status == 400:
            return (
                None,
                "No se pudo procesar la solicitud en Gemini. Revisa el nombre del modelo y tu clave de API.",
            )
        if status == 404:
            return (
                None,
                "El modelo de Gemini configurado no está disponible. Revisa la variable GEMINI_MODEL.",
            )
        if status == 429:
            return (
                None,
                "Se alcanzó el límite temporal de solicitudes de Gemini. Espera un momento e intenta de nuevo.",
            )
        if status >= 500:
            return (
                None,
                "El servicio de Gemini tiene problemas temporales. Intenta de nuevo en unos segundos.",
            )
        return (
            None,
            "Gemini devolvió un error inesperado. Por favor, intenta con otra pregunta.",
        )

    try:
        data = response.json()
    except ValueError as exc:
        logger.error("Respuesta no válida de Gemini (JSON): %s", exc)
        return (
            None,
            "Recibí una respuesta inesperada de Gemini. Por favor, intenta otra vez.",
        )

    candidates = data.get("candidates") or []
    if not candidates:
        block_reason = (data.get("promptFeedback") or {}).get("blockReason")
        logger.warning("Gemini no devolvió candidatos. blockReason=%s", block_reason)
        if block_reason:
            return (
                None,
                "No puedo responder a esa pregunta por las políticas de seguridad. Intenta con otro tema.",
            )
        return (
            None,
            "No obtuve una respuesta de Gemini para esa pregunta. ¿Puedes intentar reformularla?",
        )

    content = candidates[0].get("content") or {}
    parts = content.get("parts") or []
    text_chunks = [
        part.get("text", "")
        for part in parts
        if isinstance(part, dict) and not part.get("thought") and isinstance(part.get("text"), str)
    ]
    raw_text = " ".join(chunk.strip() for chunk in text_chunks if chunk.strip())
    cleaned_reply = clean_for_alexa_speech(raw_text)

    if not cleaned_reply:
        finish_reason = candidates[0].get("finishReason")
        logger.warning("Respuesta vacía de Gemini. finishReason=%s", finish_reason)
        if finish_reason == "SAFETY":
            return (
                None,
                "No puedo responder a eso por motivos de seguridad. ¿Quieres preguntar otra cosa?",
            )
        return (
            None,
            "No pude generar una respuesta clara esta vez. ¿Puedes repetir tu pregunta?",
        )

    return cleaned_reply, None


def _handle_gemini_turn(handler_input: HandlerInput, query: str) -> Response:
    """Ejecuta un turno de conversación con Gemini y actualiza el historial de sesión."""
    session_attr = handler_input.attributes_manager.session_attributes
    chat_history = _normalize_history(session_attr.get("chat_history"))

    reply, error_msg = query_gemini(query, chat_history)
    if error_msg or not reply:
        speech = error_msg or "Ocurrió un error al consultar a Gemini. Intenta otra vez."
        return (
            handler_input.response_builder
            .speak(speech)
            .ask(REPROMPT_TEXT)
            .response
        )

    plain_reply = html.unescape(reply)
    chat_history.append({"role": "user", "parts": [{"text": query}]})
    chat_history.append({"role": "model", "parts": [{"text": plain_reply}]})
    session_attr["chat_history"] = chat_history[-(MAX_HISTORY_TURNS * 2) :]

    return (
        handler_input.response_builder
        .speak(reply)
        .ask(REPROMPT_TEXT)
        .response
    )


def _extract_fallback_query(handler_input: HandlerInput) -> Optional[str]:
    """Intenta recuperar texto del usuario desde FallbackIntent si el payload lo incluye."""
    request = handler_input.request_envelope.request
    intent = getattr(request, "intent", None)

    if intent is not None:
        slots = getattr(intent, "slots", None) or {}
        if isinstance(slots, dict):
            for slot in slots.values():
                value = getattr(slot, "value", None)
                if isinstance(value, str) and value.strip():
                    return value.strip()

    # Revisa atributos extra o diccionarios (p. ej. simuladores o pruebas locales).
    for container in (intent, request):
        if container is None:
            continue
        for key in ("rawUtterance", "inputTranscript", "query", "text"):
            value = getattr(container, key, None)
            if isinstance(value, str) and value.strip():
                return value.strip()
        if hasattr(container, "to_dict"):
            try:
                as_dict = container.to_dict()
            except Exception:
                as_dict = {}
            if isinstance(as_dict, dict):
                for key in ("rawUtterance", "inputTranscript", "query", "text"):
                    value = as_dict.get(key)
                    if isinstance(value, str) and value.strip():
                        return value.strip()
    return None


class LaunchRequestHandler(AbstractRequestHandler):
    """Maneja la apertura de la skill (Alexa, abre mi asistente)."""

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return ask_utils.is_request_type("LaunchRequest")(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        handler_input.attributes_manager.session_attributes["chat_history"] = []
        return (
            handler_input.response_builder
            .speak(WELCOME_TEXT)
            .ask(REPROMPT_TEXT)
            .response
        )


class ChatIntentHandler(AbstractRequestHandler):
    """Maneja preguntas libres capturadas en ChatIntent."""

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return ask_utils.is_intent_name("ChatIntent")(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        query = ask_utils.get_slot_value(handler_input=handler_input, slot_name="query")
        if not query or not query.strip():
            return (
                handler_input.response_builder
                .speak(EMPTY_QUERY_TEXT)
                .ask(REPROMPT_TEXT)
                .response
            )
        return _handle_gemini_turn(handler_input, query.strip())


class FallbackIntentHandler(AbstractRequestHandler):
    """Maneja AMAZON.FallbackIntent y reenvía a Gemini si existe texto capturado."""

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return ask_utils.is_intent_name("AMAZON.FallbackIntent")(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        fallback_query = _extract_fallback_query(handler_input)
        if fallback_query:
            logger.info("Reenviando texto de FallbackIntent a Gemini.")
            return _handle_gemini_turn(handler_input, fallback_query)

        logger.info("FallbackIntent activado sin transcripción disponible.")
        return (
            handler_input.response_builder
            .speak(FALLBACK_TEXT)
            .ask(REPROMPT_TEXT)
            .response
        )


class HelpIntentHandler(AbstractRequestHandler):
    """Maneja AMAZON.HelpIntent."""

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return ask_utils.is_intent_name("AMAZON.HelpIntent")(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        return (
            handler_input.response_builder
            .speak(HELP_TEXT)
            .ask(REPROMPT_TEXT)
            .response
        )


class CancelOrStopIntentHandler(AbstractRequestHandler):
    """Cierra la sesión limpiamente con CancelIntent, StopIntent o NavigateHomeIntent."""

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return (
            ask_utils.is_intent_name("AMAZON.CancelIntent")(handler_input)
            or ask_utils.is_intent_name("AMAZON.StopIntent")(handler_input)
            or ask_utils.is_intent_name("AMAZON.NavigateHomeIntent")(handler_input)
        )

    def handle(self, handler_input: HandlerInput) -> Response:
        return (
            handler_input.response_builder
            .speak(GOODBYE_TEXT)
            .set_should_end_session(True)
            .response
        )


class SessionEndedRequestHandler(AbstractRequestHandler):
    """Maneja el cierre de la sesión por parte de Alexa."""

    def can_handle(self, handler_input: HandlerInput) -> bool:
        return ask_utils.is_request_type("SessionEndedRequest")(handler_input)

    def handle(self, handler_input: HandlerInput) -> Response:
        reason = getattr(handler_input.request_envelope.request, "reason", None)
        logger.info("Sesión finalizada. Razón: %s", reason)
        return handler_input.response_builder.response


class CatchAllExceptionHandler(AbstractExceptionHandler):
    """Captura errores no controlados y responde de forma amigable en español."""

    def can_handle(self, handler_input: HandlerInput, exception: Exception) -> bool:
        return True

    def handle(self, handler_input: HandlerInput, exception: Exception) -> Response:
        logger.error("Excepción no controlada: %s", exception, exc_info=True)
        speech = "Lo siento, ocurrió un error inesperado. ¿Puedes intentar de nuevo?"
        return (
            handler_input.response_builder
            .speak(speech)
            .ask(REPROMPT_TEXT)
            .response
        )


sb = SkillBuilder()
sb.add_request_handler(LaunchRequestHandler())
sb.add_request_handler(ChatIntentHandler())
sb.add_request_handler(FallbackIntentHandler())
sb.add_request_handler(HelpIntentHandler())
sb.add_request_handler(CancelOrStopIntentHandler())
sb.add_request_handler(SessionEndedRequestHandler())
sb.add_exception_handler(CatchAllExceptionHandler())

lambda_handler = sb.lambda_handler()
