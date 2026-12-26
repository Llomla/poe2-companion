# PoE 2 Companion v2 (Mobalytics + Árbol Pasivo Visual + Evaluador/Tasador de Raros y Únicos)

Aplicación de escritorio para Windows que **no modifica el cliente del juego ni lee su memoria**: trabaja con `Client.txt`, el portapapeles, una captura/OCR local del tooltip y la API oficial de Trade de Path of Exile 2. La importación desde Mobalytics se hace en una ventana visible y con un botón que pulsas tú; no elude protecciones anti-bot.

## 🚀 Cómo iniciar o compartir la aplicación

- **Programa normal de Windows (sin Python y sin `.bat`)**: abre **`dist\PoE2Companion\PoE2Companion.exe`**.
- **Para pasárselo a un amigo**: envía **`dist\PoE2Companion-Windows.zip`**. Solo debe descomprimirlo y hacer doble clic en `PoE2Companion.exe` (no necesita instalar Python ni librerías). El ZIP se entrega sin builds, personajes ni ajustes personales: detectará su propio `Client.txt` y creará sus datos al primer arranque.
- **Desarrollo desde código**: `python run.py`.

> **Requisito en PoE 2 para ver el Overlay encima:** en las opciones gráficas del juego selecciona **Windowed Fullscreen (Ventana sin bordes)**.

---

## ✨ Funciones incluidas

1. **🌳 Visor Interactivo del Árbol Pasivo 1.0 (Ruta Punto por Punto)**
   - Pinta en **verde** todos los nodos (incluso nodos pequeños de atributos/viaje) que `Client.txt` ya registró en tu personaje.
   - Traza automáticamente en **dorado numerado (`1 → 2 → 3...`)** el camino más corto hacia los *Notables* y *Keystones* objetivos de tu etapa actual.
   - Panel lateral con **👉 SIGUIENTE PASO**, barra de **Objetivos completados**, botón «Ver en el mapa» y lista resaltada del paso 1. El botón `🎯 Siguiente paso` y los atajos **N / B / F** (siguiente, build completa, vista completa) funcionan sin salir del visor.
   - **Árbol por partes**: tira de píldoras `PARTES:` por etapa (ordenadas cronológicamente) y selector `Ver tramo` (`Todos / 5 / 10 / 15 / 25`) para avanzar paso a paso sin abrumarse.
   - Incluye zoom con la rueda del ratón, buscador por nombre o estadística, y **doble clic** sobre cualquier Notable para añadirlo/quitarlo de tu etapa activa.

2. **🧪 Evaluador y Tasador en 1 Solo Botón (`F9`) para Raros (Amarillos) y Únicos (Naranjas)**
   - **Sin `Ctrl+C` manual**: pon el cursor sobre un objeto en PoE 2 y pulsa **`F9`** (también configurable a `F6` o `Ctrl+D`). La app envía el `Ctrl+C` local por ti y evalúa todo automáticamente. `F10` queda reservado para fijar tu equipo actual.
   - **Nota del 0 al 100 para tu Build activa** (*Tier S+, A, B, C, Descartar*) analizando DPS físico/elemental, crítico, defensas, vida, resistencias, velocidad de movimiento y niveles de gemas.
   - **Alerta Cruzada Multi-Personaje**: si un objeto es excelente para otro personaje que también juegas, te avisa en pantalla para que lo guardes en el alijo.
   - **Tasación en el Market por ATRIBUTOS (como el mercado de PoE)**: la búsqueda **nunca filtra por nombre/base del objeto**. Selecciona los atributos más buscados (ej.: `+2 Spell Skills`, `+Spirit`, `+All Attributes`, `Int/Str/Dex`, `Mana`, `Cast Speed`) al ~85–90% del *roll* y consulta en vivo cuánto valen objetos con esos mismos atributos en tu liga, aunque sean de otras clases. Los atributos de tu build activa (o del override manual de daño) se priorizan; los stats genéricos (vida/res) solo se usan como relleno. Al tasar un objeto, se guarda su **familia de ranura** y la comparación se restringe a esa ranura (un anillo se compara solo con anillos, un amuleto solo con amuletos, etc.). En la pestaña Mercado puedes buscar directamente, p. ej.: `spirit>=20 spell_gems>=2 all_attr>=10` (búsqueda manual sin restricción de ranura).
   - **OCR pasivo del tooltip**: si dejas el cursor quieto sobre un objeto equipado, compara su tooltip con tu equipo registrado (`F10`) y muestra un aviso de mejora.
   - **Comparación contra tu equipo real**: `F9` ya no compara con una ranura vacía. Primero fija tu pieza actual con **`F10`**; la tarjeta muestra en verde **por qué** cambia (affinity, DPS/vida/resistencias) y exige un margen mínimo. Sin base `F10`, la tarjeta avisa en ámbar de que no puede afirmar una mejora.
   - **Daño buscado por la build**: la app guarda los tipos de daño (físico/fuego/frío/rayo/caos) desde habilidades, soportes, mecánicas y notas de equipo, los muestra en la barra de equipo y en la pestaña de evaluación, y **penaliza el daño irrelevante**. Un objeto que solo sube fuego en una build de rayo no se recomienda.

3. **💱 Cambio de Divisas en Vivo + Detector de *Price-Fixers***
   - Consulta en vivo las tasas `Divine ↔ Exalted` y `Chaos ↔ Exalted` de tu liga activa en el Currency Exchange oficial.
   - Marca con **`⚠️ Posible Price-Fix`** los primeros listados anormalmente baratos y calcula el **Precio Real Estable** excluyéndolos. La mediana se calcula sobre una muestra limitada de anuncios: es una estimación, no el mercado completo.

4. **⚡ Captura Profunda en 1 Clic de Mobalytics + Builds Preconfiguradas**
   - Se crean dos guías base automáticamente. Si tus personajes ya aparecen en `Client.txt`, se vinculan solos; si no, puedes asignarlos manualmente.
   - En la ventana interactiva de Mobalytics incluye el botón **`⚡ Captura Profunda en 1 Clic`** para recorrer y extraer todas las variantes automáticamente.
   - La extracción lee los sockets reales de Mobalytics (`data-socket-skill-slug` / `data-socket-gem-slug`) para gemas y soportes, y los enlaces de base de datos para objetos. Los enlaces de navegación y el índice ya no se cuentan como equipo.
   - El resumen distingue **grupos de gemas**, **notas de equipo** y **entidades de evidencia**. Los avisos de etapas parciales se muestran con recuento (por ejemplo, “7 etapa(s) sin notas de equipo”) para no confundirlos con un fallo global. Si no hay gemas ni equipo en absoluto, la app avisa y pregunta antes de importar un borrador incompleto.
   - El árbol se lee del estado Apollo de Mobalytics (`__PRELOADED_STATE__ → buildVariants.values[*].passiveTree.selectedSlugs`, con IDs `node-50084`) y se mapea 1:1 contra el árbol oficial 1.0 de PoB2. Cada variante captura **sus propios nodos** del árbol principal, ascendencia y sets; el `priorityList` aporta los nombres de los notables. No se inventa ningún nodo: solo se importan IDs reales.
   - La **ascendencia se deduce de esos nodos reales**, no del título antiguo de la build. Así, un cambio de `Assassin` a `Infiltrator` (o su alias en español `Infiltrador`) actualiza el medallón central y la ruta de ascendencia del visor 1:1.
   - Si una build antigua o un cambio del sitio impide extraer los nodos, el texto del encabezado se conserva como **resumen del árbol** en las notas de la etapa. El mapa 1:1 conserva las pasivas existentes al reemplazarla por una recaptura sin nodos y mantiene el historial de asignaciones del personaje al reescanear `Client.txt`. Si la etapa no trae nodos, el mapa, el panel y el overlay lo avisan: pega una build de Path of Building o añade nombres en el editor para recuperar el camino paso a paso.
   - Si aparece Cloudflare/login, la barra se reintenta sola; si cierras la ventana sin guardar, se conserva un borrador y la app explica el motivo.
   - El botón **⚡ Re-sincronizar desde Mobalytics** vuelve a capturar la URL de la build. Si ya existe una build con esa URL, elige **Reemplazar etapas** para actualizar gemas, equipo, nodos del árbol y ascendencia; **Fusionar sin borrar** solo añade etapas nuevas y conserva la anterior.
   - También admite importar códigos PoB/PoE2 y texto copiado desde Mobalytics.

5. **🛡️ Avisos de Cambio de Acto / Gear Check + Alertas de Venta de tu Tienda**
   - Recordatorios contextuales de penalizaciones de resistencias por Acto y mejoras clave de arma según tu nivel.
   - Aviso flotante en el Overlay cuando un comprador te susurra para comprar un objeto de tu alijo (`Tab`, columna y fila).

6. **⚒️ Simulador de Crafteo, Reforjas (3→1) y Desguace**
   - Arte oficial real de PoE 2 (`poe2db.tw`) para orbes, esencias, presagios, runas, Soul Cores, catalysts, emociones destiladas, armas, armaduras, joyería y **Waystones T15** (con alerta de mods peligrosos).
   - Interacción estilo juego: clic derecho sobre un material para agarrarlo en el cursor, clic izquierdo en el ítem para aplicarlo y `Esc`/clic derecho para soltar.
   - Incluye **Orbes Greater/Perfect**, **Presagios (Omens)** con vista previa en naranja de *Omen of Whittling*, **Delirium Instill** en amuletos, importación de tu equipo **`F10`**, comparador **Antes/Después**, **Proyectos persistentes** (`data/crafting_projects.json`), inspector de **Mods (Tiers)**, **Simular ×50**, acceso directo **En Mercado**, guía **«Cómo Craftear para mi Build»** y **Reforjas (3→1) / Desguace**.

7. **👤 Personaje & Sesión (Paperdoll + Tracker + Loot Filter `.filter` + Compartir Build)**
   - **Paperdoll visual de 10 ranuras** con tu equipo registrado vía `F10`, barras de resistencias al 75%, detector de la pieza más débil y accesos rápidos a `⚒️ Forja` y `💰 Mejorar`.
   - **Tracker de Sesión y Mapas** en vivo desde `Client.txt`: mapas/hora, duración media, muertes y susurros de trade.
   - **Generador de Loot Filter (`.filter`)** personalizado para PoE 2 y exportación/importación portable en 1 clic con código **`POE2B1:...`** desde la pestaña `Mis Builds`.

8. **⭐ Watchlist de Mercado + Conversor de Divisas**
   - Guarda búsquedas por atributos en la pestaña Mercado y pulsa **`🔄 Revisar`** para comprobar en segundo plano el precio mínimo de todas tus búsquedas guardadas (con pausa suave entre consultas para respetar los límites de la API).
   - Incluye mini-conversor en vivo **`Divine ↔ Chaos ↔ Exalted`** según las tasas de tu liga activa.

---

## 📖 Cómo leer tu build (según lo que necesites)

La guía ya no se muestra como un bloque único. Hay **dos niveles de lectura**:

1. **En 30 segundos (siempre visible en Inicio)**: la tarjeta **⚡ TU BUILD EN 30 SEGUNDOS** responde cuatro preguntas sin necesidad de abrir nada: qué nodo subir ahora, qué combo usar, qué gemas tienes equipadas y qué stats de equipo priorizar.
2. **Por necesidad (pestañas de Inicio)**: `🧭 Árbol` (ruta paso a paso hacia los notables), `💎 Gemas` (habilidades y soportes), `🛡️ Equipo` (stats clave y únicos), `🔥 Cómo jugar` (rotación y combos), `🏆 Decisiones` (recompensas de campaña y orden de ascendencia) y `🧠 Mecánicas` (notas completas). Cada pestaña lleva un subtítulo que indica para qué sirve y tiene su propio scroll.
3. **En partida (Overlay / F7)**: la línea **👉 AHORA** muestra siempre la acción inmediata con el orden de prioridad `1️⃣ Atributos buscados → 2️⃣ Equipo → 3️⃣ Habilidades`. Las pestañas `🎯 Prioridades / 🧬 Atributos / 🛡️ Equipo / 💎 Habilidades / ⚡ Combo` permiten consultar solo lo necesario. El **árbol de pasivas no se duplica** aquí: se abre con 🗺️ en su visor 1:1, donde están los botones `🎯 Siguiente paso` y `🌟 Build Completa`.

Las píldoras numeradas de etapa y el botón `🔄 Auto por Nivel` siguen indicando en qué punto de la progresión estás.

---

## ⌨️ Atajos globales en partida

- **`Alt+P`** (configurable a `F4` / `Ctrl+Space`): abrir o ocultar la **App Completa Superpuesta** directamente encima de PoE 2 sin Alt-Tab (con los 3 modos: **Minimizado / Mini-HUD**, **◱ Expandido Flotante** y **⛶ Pantalla Completa**). Pulsa **`Esc`** o **`🎮 Juego`** para volver al instante a Path of Exile 2.
- **`F7`**: si la **App Completa** está abierta encima del juego (en Pantalla Completa o Flotante), la oculta devolviendo el foco a PoE 2 y al volver a pulsar `F7` la reabre en la **misma pestaña y modo**. Si solo está el Mini-HUD, muestra/oculta el Mini-HUD.
- **`F8`**: activar / desactivar **Modo Click-Through (Fantasma)** para que tus clics pasen directo al juego durante combates.
- **`F9` (1 solo botón)**: evaluar y tasar el objeto sobre el que está el cursor.
- **`F10`**: registrar el objeto señalado como equipo equipado de tu personaje activo.
- **`F6` / `Ctrl+D`**: alternativas configurables para la evaluación rápida.
- **`Ctrl+K`** (con la App abierta): **Buscador Universal** de nodos del árbol, únicos naranjas, gemas, zonas con bono, pestañas y comandos (`/hideout`, `/remaining`, etc.).
- **`1–7`** (con la App abierta): cambio instantáneo entre pestañas.

### 🆕 Herramientas In-Game integradas (Cero Alt-Tab)
- **Detector de Waystones (`F9` / `Ctrl+C`)**: evalúa si una Waystone es `SEGURA`, `PRECAUCIÓN` o `PELIGROSA` según tu build (crítico, leech/regen, cooldowns, ES/evasión, daño principal) y copia la Regex anti-peligro en 1 clic.
- **Cola de Trade (`👤 Personaje → 💬 Trade`)**: historial de compradores activos desde `Client.txt` con alijo/posición y respuestas `/whisper` en 1 clic (`1 min`, `Invitar`, `Vendido`, `Gracias`).
- **Generador Regex PoE 2 (`👤 Personaje → 🔎 Regex`)**: presets de 1 clic para Waystones seguras, vendedores (`+25% Vel.`, `+Niveles`, `Spirit`) y objetos/gemas de tu build.
- **Chuleta PoE 2 (`👤 Personaje → 📖 Chuleta`)**: 10 Emociones Destiladas, recetas buscables de Instill con botón al mapa 1:1, Trials (Sekhemas y Chaos) y los 7 Jefes Pinnacle con sus únicos exclusivos.
- **Barra 1-Línea (`▬` en el Mini-HUD)** para farmear mapas, **Modo Calco (`👁️ Calco` en el Árbol 1:1)** (~48% opacidad) y **avisos discretos de progresión** sin robar foco.

Los atajos solo se capturan cuando Path of Exile 2 o la propia app están en primer plano.

## 🔐 Sesión y privacidad

`POESESSID` es opcional. Si lo guardas, se cifra con **DPAPI de Windows** para el usuario actual (`poesessid_protected` en `settings.json`); nunca se escribe en texto plano. Si el equipo no permite cifrado, el token solo queda en memoria durante la sesión.

Los registros de importación de Mobalytics se guardan en `data/logs/mobalytics_import_*.log` y pueden incluir la URL de la build y recuentos, nunca el `POESESSID`. Los archivos de `data/` que se generan al jugar (`builds.json`, `characters.json`, `settings.json`, `crafting_projects.json`) son personales: no los incluyas al compartir la app.

## ✅ Compatibilidad Windows y falsos positivos

- **Solo Windows 10/11 (64-bit).**
- **WebView2 Runtime** es necesario para importar desde Mobalytics. Si falta, la app muestra aviso y enlace oficial de descarga.
- **OCR pasivo** usa `Windows.Media.Ocr`/PowerShell local; si no está disponible, la app lo desactiva con aviso y F9/F10 manual siguen funcionando.
- **Hotkeys**: si F7/F8/F9/F10 están ocupadas por otra app, la app lo informa y puedes usar botones o cambiar la tecla.
- **Diagnóstico**: en Ajustes, `🩺 Diagnóstico del sistema` comprueba WebView2/OCR/atajos/`Client.txt`/escritura de datos, permite **copiar el reporte** (sin datos personales) y re-registrar atajos.
- **Daño buscado**: se detecta desde la build, pero puedes forzarlo en Ajustes (`🎯 Daño buscado (override)`, ej. `fuego, rayo`). Se usa en F9/F10, alertas y mercado.
- **Anillos**: F9 compara el candidato contra **ambos** anillos fijados con F10 y usa la referencia más favorable.
- **Inventario por lotes (nuevo)**: en la pestaña Tasador activa **“Modo lote inventario”**. Luego en PoE2 abre el inventario y pulsa **F10** (o **Ctrl+C**) sobre cada objeto: se guardan en el inventario escaneado del personaje. Después, al encontrar un drop pulsa **F9** y la app lo compara contra ese inventario guardado (sin repetir F10). Verás un panel con la lista guardada (quitar/fijar como equipado). Por seguridad, el modo se desactiva al cambiar de personaje o si PoE2 deja de estar activo ~1 min, y Ctrl+C pasa a GUARDAR (no evaluar) mientras esté activo.
- **Defender/SmartScreen**: un exe PyInstaller sin firma puede dar falso positivo. Verifica `SHA256SUMS.txt` (`Get-FileHash`), descarga solo desde la fuente oficial y no ejecutes si el hash no coincide. El ejecutable incluye metadatos de versión y no usa UPX.

## 🛠️ Desarrollo, pruebas y build

```powershell
python -m pip install -r requirements-dev.txt
python -m unittest discover -s tests
python run.py
```

Para regenerar el ejecutable:

```powershell
python -m PyInstaller PoE2Companion.spec --noconfirm
```

`build_seed_data/` contiene solo datos genéricos (árbol, índice de iconos y caché de catálogo) y debe permanecer sin `builds.json`, `characters.json` ni `settings.json`.

## 🌐 Fuentes externas

El árbol se genera a partir del `tree.lua` de PathOfBuilding-PoE2, los iconos se descargan de `cdn.poe2db.tw` y la captura de builds depende del estado del DOM de Mobalytics. Si alguna de esas fuentes cambia, puede ser necesario actualizar el caché o el importador.

## Open Source, ToS y Auto-Actualización

- **Repositorio oficial y Releases:** https://github.com/Llomla/poe2-companion/releases
- **100% Open Source (Licencia MIT):** todo el código fuente está público y auditado sin lectura de memoria del juego ni automatizaciones múltiples (1 clic = 1 acción).
- **Auto-Actualización en 1 clic:** la app comprueba `Llomla/poe2-companion` al iniciar (configurable en **Ajustes → Actualizaciones de la App**). Al actualizar, verifica `SHA256SUMS.txt` y **conserva intacta tu carpeta `data/`** (builds, personajes, equipo y ajustes).
- **Publicar una nueva versión:** `powershell -ExecutionPolicy Bypass -File scripts\publish_release.ps1 -BumpVersion 2.0.1`

