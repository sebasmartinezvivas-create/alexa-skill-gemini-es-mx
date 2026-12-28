# Alexa Skill con Google Gemini (es-MX)

Proyecto completo de **Alexa-hosted Skill (Python)** en español de México (`es-MX`) para conectar cualquier Amazon Echo con la API REST de **Google Gemini**, inspirado en la arquitectura de [WandLZhang/alexa-skill-gemini](https://github.com/WandLZhang/alexa-skill-gemini) y modernizado para `gemini-2.5-flash`.

No modifica el firmware del Echo: al dejar la skill en modo **Development** dentro de tu cuenta de Amazon, queda disponible automáticamente en todos los dispositivos Echo vinculados a esa misma cuenta.

---

## Estructura del proyecto

```text
alexa-skill-gemini-es-mx/
├── .gitignore
├── README.md
├── skill.json
├── test_local.py
├── interactionModels/
│   └── custom/
│       └── es-MX.json
└── lambda/
    ├── .env.example
    ├── lambda_function.py
    └── requirements.txt
```

---

## 1. Obtener tu API key de Google Gemini

1. Entra a [Google AI Studio](https://aistudio.google.com/apikey).
2. Inicia sesión con tu cuenta de Google y haz clic en **Create API key**.
3. Copia la clave y guárdala en un lugar seguro. **Nunca la subas a un repositorio público de GitHub.**

---

## 2. Subir este proyecto a GitHub

> El archivo `.gitignore` ya protege `lambda/.env` para que tus credenciales nunca se suban por accidente.

Desde una terminal dentro de la carpeta del proyecto:

```bash
git init
git add .
git commit -m "Alexa Skill con Google Gemini (es-MX)"
git branch -M main
git remote add origin https://github.com/TU_USUARIO/alexa-skill-gemini-es-mx.git
git push -u origin main
```

Asegúrate de que el repositorio sea **público** si vas a usar la opción **Import Skill** en Alexa Developer Console.

---

## 3. Crear e importar la Skill en Alexa Developer Console

1. Entra a [Alexa Developer Console](https://developer.amazon.com/alexa/console/ask) con **la misma cuenta de Amazon** de tu Echo.
2. Haz clic en **Create Skill**.
3. Configura los datos iniciales:
   - **Skill name**: `Asistente Gemini` (o el nombre que prefieras).
   - **Primary locale**: `Spanish (MX)`.
   - **Type of experience**: `Other` → `Custom`.
   - **Hosting service**: `Alexa-hosted (Python)`.
   - **Hosting region**: `US East (N. Virginia)`.
4. Haz clic en **Create Skill**.
5. En la pantalla **Choose a template**, selecciona **Import Skill** y pega la URL de tu repositorio de GitHub:
   ```text
   https://github.com/TU_USUARIO/alexa-skill-gemini-es-mx.git
   ```
   *(Alternativa: si prefieres **Start from Scratch**, copia manualmente el contenido de `interactionModels/custom/es-MX.json` en la pestaña **Build → JSON Editor**, y los archivos de `lambda/` en la pestaña **Code**).*
6. En **Build → Invocations → Skill Invocation Name**, verifica o cambia cómo abrirás la skill (por defecto: `mi asistente`, en minúsculas y sin marcas registradas).
7. Haz clic en **Save** y luego en **Build Skill**.

---

## 4. Configurar `lambda/.env` y desplegar

1. Ve a la pestaña **Code** en Alexa Developer Console.
2. Dentro de la carpeta `lambda/`, crea un nuevo archivo llamado `.env` (puedes copiar el contenido de `lambda/.env.example`):
   ```env
   GOOGLE_API_KEY=AIzaSyTU_CLAVE_AQUI
   GEMINI_MODEL=gemini-2.5-flash
   ```
3. Haz clic en **Save** y después en **Deploy**.

---

## 5. Activar modo Development y probar en tu Echo

1. Ve a la pestaña **Test**.
2. En el menú superior **Skill testing is enabled in:** cambia de **Off** a **Development**.
3. Prueba primero en el simulador de la consola escribiendo o diciendo: `abre mi asistente`.
4. En tu Echo di:
   - *"Alexa, abre mi asistente"*
   - *"dime qué es un agujero negro"*
   - *"explícame por qué el cielo es azul"*
   - *"para"* o *"cancelar"* para cerrar la conversación.

---

## Pruebas locales (`test_local.py`)

Puedes probar la validación de JSON, limpieza SSML y flujo de conversación antes de subir a GitHub:

```bash
python -m venv .venv
.venv\Scripts\activate
pip install -r lambda\requirements.txt

# Prueba simulada (sin consumir cuota ni requerir API key)
python test_local.py --mock

# Prueba en vivo (requiere haber creado lambda/.env con tu GOOGLE_API_KEY)
python test_local.py --live
```

---

## Notas técnicas

- **Por qué no hay `"{query}"` aislado en `es-MX.json`**: Alexa no permite usar el slot `AMAZON.SearchQuery` sin una frase portadora (*carrier phrase*) como `dime {query}` o `explícame {query}`; si se deja solo, *Build Skill* falla con error de validación.
- **Sensibilidad de `AMAZON.FallbackIntent`**: Se configuró en `LOW` para reducir falsos positivos y mejorar la captura de preguntas en `ChatIntent`. Cuando Alexa invoca `FallbackIntent` en un Echo real normalmente no entrega la transcripción de voz en el JSON; por eso la skill responde pidiendo reformular con una frase portadora, aunque si algún payload o simulador sí incluye texto, el handler lo reenvía automáticamente a Gemini.
- **Límite de tiempo de Alexa (8 segundos)**: `lambda_function.py` usa `requests` directo al endpoint REST `v1beta/models/{model}:generateContent` con `timeout=6.5` y, cuando el modelo es `gemini-2.5-flash`, agrega `thinkingConfig: {"thinkingBudget": 0}` para evitar latencia adicional de razonamiento.
- **Limpieza SSML y voz natural**: La respuesta pasa por `clean_for_alexa_speech()`, que elimina Markdown, bloques de código, URLs y emojis, recorta en límite de oración si es muy larga y escapa `&`, `<` y `>` para no romper el SSML de Alexa.
- **Conversación multi-turno**: El historial se guarda en `session_attributes["chat_history"]` y se recorta automáticamente a los últimos **6 turnos** (12 mensajes).
