# Alexa Skill con Google Gemini (es-MX)

Proyecto completo de **Alexa Skill en Python** para español de México (`es-MX`) que conecta cualquier Amazon Echo con la API REST de **Google Gemini** (`gemini-3.5-flash-lite`, que sustituye al obsoleto `gemini-2.5-flash`), inspirado en la arquitectura de [WandLZhang/alexa-skill-gemini](https://github.com/WandLZhang/alexa-skill-gemini).

> **Actualización diciembre 2026:** Desde el **8 de diciembre de 2026**, Amazon deshabilitó la creación de nuevas skills **Alexa-hosted**. Ahora todas las skills nuevas usan **Provision your own**. Este repositorio mantiene `lambda/lambda_function.py` compatible con AWS Lambda y además incluye un **endpoint HTTPS serverless gratuito para Vercel** (`api/alexa.py`) que no requiere tarjeta bancaria ni AWS.

No modifica el firmware del Echo: al dejar la skill en modo **Development** dentro de tu cuenta de Amazon, queda disponible automáticamente en todos los dispositivos Echo vinculados a esa misma cuenta.

---

## Estructura del proyecto

```text
alexa-skill-gemini-es-mx/
├── .gitignore
├── README.md
├── requirements.txt           # Dependencias para Vercel Python runtime
├── vercel.json                # Configuración de api/alexa.py en Vercel
├── skill.json                 # Manifiesto ASK (es-MX)
├── test_local.py              # Pruebas locales (--mock / --live)
├── api/
│   └── alexa.py               # Endpoint HTTPS para Vercel (reutiliza lambda_function.py)
├── interactionModels/
│   └── custom/
│       └── es-MX.json         # Modelo de voz en español de México
└── lambda/
    ├── .env.example
    ├── lambda_function.py     # Lógica principal de la skill y llamada REST a Gemini
    └── requirements.txt       # Dependencias para AWS Lambda / entorno local
```

---

## 1. Obtener tu API key de Google Gemini

1. Entra a [Google AI Studio](https://aistudio.google.com/apikey).
2. Inicia sesión con tu cuenta de Google y haz clic en **Create API key** (o reutiliza una existente).
3. Copia la clave y guárdala en un lugar seguro. **Nunca la subas a un repositorio público de GitHub.**

---

## 2. Subir este proyecto a GitHub

> El archivo `.gitignore` ya protege `lambda/.env`, `.env` y `.venv/` para que tus credenciales nunca se suban por accidente.

```bash
git init
git add .
git commit -m "Alexa Skill con Google Gemini (es-MX)"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/alexa-skill-gemini-es-mx.git
git push -u origin main
```

---

## 3. Desplegar el backend gratis en Vercel (sin tarjeta)

1. Entra a [https://vercel.com/new](https://vercel.com/new) e inicia sesión con **Continue with GitHub** (plan **Hobby** gratuito).
2. Busca tu repositorio `alexa-skill-gemini-es-mx` y haz clic en **Import**.
3. En **Environment Variables**, agrega:
   - `GOOGLE_API_KEY` = tu API key de Google AI Studio
   - `GEMINI_MODEL` = `gemini-3.5-flash-lite`
   - *(Opcional, recomendado para mayor seguridad)* `ALEXA_SKILL_ID` = el Skill ID (`amzn1.ask.skill....`) una vez creada la skill en Amazon.
4. Haz clic en **Deploy** y espera a que termine.
5. Verifica que la URL de producción responda:
   ```text
   https://TU-PROYECTO.vercel.app/api/alexa
   ```
   Al abrirla en el navegador (`GET`) debe mostrar:
   ```json
   {"status": "ok", "skill": "Asistente Gemini (es-MX)"}
   ```

---

## 4. Crear y configurar la Skill en Alexa Developer Console (`Provision your own`)

1. Entra a [Alexa Developer Console](https://developer.amazon.com/alexa/console/ask) con **la misma cuenta de Amazon** de tus Echo.
2. Haz clic en **Create Skill**.
3. Configura:
   - **Skill name**: `Asistente Gemini`
   - **Primary locale**: `Spanish (MX)` / `Spanish (Mexico)`
   - **Type of experience**: `Other` → `Custom`
   - **Hosting service**: `Provision your own`
4. En plantillas, elige **Start from Scratch** → **Create Skill**.
5. Ve a **Build → Interaction Model → JSON Editor**, pega el contenido de `interactionModels/custom/es-MX.json`, haz clic en **Save** y luego en **Build Skill**.
6. Ve a **Build → Endpoint**:
   - Selecciona **HTTPS**.
   - En **Default Region** pega tu URL de producción de Vercel:
     ```text
     https://TU-PROYECTO.vercel.app/api/alexa
     ```
   - En **Select SSL certificate type**, elige:
     **`My development endpoint is a sub-domain of a domain that has a wildcard certificate from a certificate authority`**.
   - Haz clic en **Save Endpoints**.

---

## 5. Activar modo Development y probar en tu Echo

1. Ve a la pestaña **Test**.
2. Cambia **Skill testing is enabled in:** de **Off** a **Development**.
3. Prueba en el simulador escribiendo `abre mi asistente` y luego `dime qué es la fotosíntesis`.
4. En tu Echo di:
   - *"Alexa, abre mi asistente"*
   - *"dime qué es un agujero negro"*
   - *"explícame por qué el cielo es azul"*
   - *"para"* o *"cancelar"* para cerrar la conversación.

---

## Pruebas locales (`test_local.py`)

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt

# Prueba simulada (sin consumir cuota ni requerir API key)
python test_local.py --mock

# Prueba en vivo (requiere haber creado lambda/.env con tu GOOGLE_API_KEY)
python test_local.py --live
```

---

## Notas técnicas

- **Por qué no hay `"{query}"` aislado en `es-MX.json`**: Alexa no permite usar el slot `AMAZON.SearchQuery` sin una frase portadora (*carrier phrase*) como `dime {query}` o `explícame {query}`; si se deja solo, *Build Skill* falla con error de validación.
- **Sensibilidad de `AMAZON.FallbackIntent`**: Se configuró en `LOW` para reducir falsos positivos y mejorar la captura de preguntas en `ChatIntent`. Cuando Alexa invoca `FallbackIntent` en un Echo real normalmente no entrega la transcripción cruda; por eso la skill pide reformular con una frase portadora, aunque si algún payload sí incluye texto lo reenvía automáticamente a Gemini.
- **Límite de tiempo de Alexa (8 segundos)**: `lambda_function.py` llama directo al endpoint REST `v1beta/models/{model}:generateContent` con `timeout=6.5` y, cuando el modelo es `gemini-3.5-flash-lite` (o `gemini-helium`), agrega `thinkingConfig: {"thinkingLevel": "minimal"}` para minimizar la latencia.
- **Limpieza SSML y voz natural**: `clean_for_alexa_speech()` elimina Markdown, bloques de código, URLs y emojis, recorta en límite de oración si es muy larga y escapa `&`, `<` y `>`.
- **Conversación multi-turno**: El historial se guarda en `session_attributes["chat_history"]` y se recorta automáticamente a los últimos **6 turnos** (12 mensajes).
- **Seguridad opcional en Vercel**: Puedes definir la variable de entorno `ALEXA_SKILL_ID` en Vercel para rechazar con HTTP `403` cualquier POST que no provenga de tu skill.
