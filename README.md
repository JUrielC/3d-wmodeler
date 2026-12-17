# 3d-wmodeler (`modelador-3d`)

Skill para agentes de IA que genera assets 3D en formato `.glb` listos para web (`Three.js` / `GLTFLoader`) mediante un **harness determinista en Python**.

En lugar de pedirle al agente que escriba geometría 3D en código —donde suele producir figuras de bloques con primitivas básicas—, esta herramienta separa responsabilidades: el agente diseña una **especificación JSON declarativa** y un motor matemático local basado en **Signed Distance Fields (SDF)** construye la malla, la optimiza, hornea texturas PBR y genera una hoja de revisión visual para que el agente verifique y corrija su propio resultado antes de exportar.

---

## El problema que resuelve

Desarrollar un proyecto web 3D sin un diseñador 3D en el equipo —ni experiencia previa en herramientas como Blender— suele obligar a depender de catálogos de modelos de terceros (inconsistentes entre sí o sujetos a licencias) o de servicios externos de pago. Por otro lado, cuando un agente de programación intenta construir escenas en Three.js desde cero sin herramientas especializadas, recurre a ensamblar `BoxGeometry`, `CapsuleGeometry`, `SphereGeometry` o `CylinderGeometry`, obteniendo personajes y objetos rígidos con apariencia de cubos.

`3d-wmodeler` elimina esa dependencia de modeladores externos y herramientas de esculpido encapsulando la complejidad geométrica fuera del LLM:

- **Autonomía para desarrolladores sin perfil de diseño 3D:** permite producir personajes, muebles y props coherentes directamente desde el flujo de desarrollo, sin Blender, sin depender de assets de terceros y sin APIs externas.
- **Contrato declarativo:** el agente únicamente describe piezas, medidas en metros, materiales y uniones en JSON, siguiendo un esquema cerrado ([`references/spec.md`](references/spec.md)).
- **Motor determinista local (`scripts/sdfmodel/`):** evalúa primitivas matemáticas y operaciones booleanas con mezclado suave (*smooth union/subtraction*), extrae una malla continua mediante *Marching Cubes* (`scikit-image`), reduce triángulos al presupuesto objetivo (`pyfqmr`), desenvuelve UVs (`xatlas`), hornea mapas PBR (color, *roughness/metalness*, oclusión ambiental, emisión y patrones procedurales) y empaqueta un `.glb` estándar.
- **Humanoides listos para animar:** el tipo `"humanoid"` genera anatomía paramétrica, ropa, esqueleto de **23 huesos** (nomenclatura estilo Mixamo sin prefijo) y 5 animaciones procedurales (`idle`, `walk`, `run`, `aim`, `death`), además de admitir accesorios acoplados a huesos específicos (`parts` + `bone`).

---

## Arquitectura del flujo agéntico

El valor central del proyecto es el **harness de verificación visual** y el control de alucinaciones sobre el ciclo de generación:

```mermaid
flowchart LR
    A["Prompt del usuario"] --> B["Agente IA<br/>(diseña JSON Spec)"]
    B --> C["Motor SDF en Python<br/>(--quality draft --sandbox)"]
    C --> D["Hoja de revisión<br/>work/&lt;id&gt;/preview.png + AVISO:"]
    D --> E{"Validación visual<br/>(checklist, máx. 5 iter.)"}
    E -- "Ajustes en JSON" --> B
    E -- "Aprobado" --> F["Compilación final<br/>(--quality final)"]
    F --> G["Asset .glb<br/>(Three.js / GLTFLoader)"]
```

### Ciclo iterativo con evaluación visual

1. **Borrador aislado (`draft --sandbox`):** el motor compila en segundos a menor resolución y escribe únicamente en `work/<id>/`, sin tocar los archivos del proyecto destino. Genera `work/<id>/preview.png` (múltiples vistas ortogonales/perspectiva con cuadrícula de escala en metros y poses de animación en humanoides), `work/<id>/stats.json` y avisos automáticos (`AVISO:`) sobre piezas flotantes, dimensiones fuera de `expect` o densidad de rejilla.
2. **Inspección multimodal contra checklist:** el agente abre `work/<id>/preview.png` y evalúa silueta, escala real, contacto entre piezas, materiales, artefactos de malla y deformación de poses (ver checklist completo en [`SKILL.md`](SKILL.md)).
3. **Iteración acotada:** cada corrección se aplica sobre el JSON (no sobre la malla ni el código del motor) con un tope de **5 iteraciones** para evitar bucles infinitos.
4. **Compilación final (`final`):** una vez aprobada la hoja, compila con la resolución y presupuesto de triángulos definitivos y exporta el `.glb` a `<repo>/public/models/<id>.glb` (o a la ruta indicada con `--out-dir`).

### Guardrails contra alucinaciones

- **Separación de código y datos:** el agente tiene prohibido modificar `scripts/sdfmodel/` o editar archivos `.glb`; cualquier fallo se corrige en la especificación.
- **Esquema estricto:** `load_spec()` rechaza campos desconocidos con errores accionables que remiten a [`references/spec.md`](references/spec.md), evitando que el modelo invente parámetros inexistentes.
- **Sistema de coordenadas fijo:** medidas reales en metros, `+Y` hacia arriba, frente en `+Z` e izquierda del personaje en `+X`.
- **Fronteras explícitas:** las capacidades no soportadas están documentadas en [`SKILL.md`](SKILL.md) para que el agente informe las limitaciones en lugar de improvisar resultados defectuosos.
- **Cero dependencias externas pesadas:** `scripts/setup_env.py` crea un `.venv` local (Python 3.10–3.13) multiplataforma (Windows, macOS, Linux). El renderizado de previews es 100 % por software en CPU: no requiere GPU, navegador *headless* ni API keys.

---

## Instalación y uso rápido

### 1. Instalar la skill en un proyecto

Clona el repositorio dentro de la carpeta de skills del agente (por ejemplo, `.agents/skills/modelador-3d/` para Claude Code y agentes compatibles con `SKILL.md`):

```bash
git clone https://github.com/JUrielC/3d-wmodeler.git .agents/skills/modelador-3d
```

### 2. Dependencias de Python (sin servidor ni entorno activo)

No es necesario levantar ningún servidor ni activar manualmente un entorno virtual para usar la skill: el agente invoca los scripts bajo demanda al compilar o revisar un modelo. Solo necesita Python **3.10 a 3.13** con las librerías de [`scripts/requirements.txt`](scripts/requirements.txt) (`numpy`, `scipy`, `scikit-image`, `pyfqmr`, `xatlas`, `pillow` y `trimesh`).

Puedes dejarlo listo de dos formas:

- **Opción recomendada (entorno aislado, una sola vez):** ejecuta `setup_env.py` —o deja que el propio agente lo ejecute la primera vez siguiendo el Paso 0 de [`SKILL.md`](SKILL.md)— para crear `scripts/.venv` sin modificar el Python del sistema:

```bash
cd .agents/skills/modelador-3d/scripts
python setup_env.py
```

- **Opción directa (sin `.venv` dedicado):** instala las dependencias en tu Python global o entorno existente y pásale la skill directamente al agente:

```bash
pip install -r .agents/skills/modelador-3d/scripts/requirements.txt
```

En los comandos manuales siguientes, si usaste `setup_env.py`, reemplaza `python` por el intérprete dentro de `scripts/` (`.venv/bin/python` en macOS/Linux o `.venv\Scripts\python.exe` en Windows).

### 3. Crear y compilar un modelo

Crea una especificación en `specs/<id>.json` (el `id` admite únicamente minúsculas, números y `_`). Puedes partir de las plantillas en `examples/`.

Ejemplo mínimo de un prop (`specs/barril_metalico.json`):

```json
{
  "id": "barril_metalico",
  "type": "prop",
  "triangles": 5000,
  "expect": { "height": 0.88 },
  "materials": {
    "pintura": {
      "color": "#3f5a46",
      "roughness": 0.55,
      "metalness": 0.35,
      "variation": 0.12,
      "grime": 0.6
    }
  },
  "parts": [
    {
      "name": "cuerpo",
      "shape": "lathe",
      "smooth": true,
      "material": "pintura",
      "profile": [[0.27, 0.0], [0.29, 0.22], [0.30, 0.44], [0.29, 0.66], [0.27, 0.88]]
    }
  ]
}
```

Desde `scripts/`, ejecuta el flujo `draft` → revisión visual → `final`:

```bash
# 1. Borrador rápido en sandbox (escribe solo en work/barril_metalico/)
.venv/bin/python build_model.py --spec ../specs/barril_metalico.json --quality draft --sandbox

# 2. Inspeccionar la hoja de revisión generada:
#    ../work/barril_metalico/preview.png

# 3. Una vez validada, generar el asset final (por defecto en <repo>/public/models/)
.venv/bin/python build_model.py --spec ../specs/barril_metalico.json --quality final

# Opcional: especificar carpeta de salida personalizada
.venv/bin/python build_model.py --spec ../specs/barril_metalico.json --quality final --out-dir /ruta/destino
```

Para construir un personaje con esqueleto y animaciones, usa `"type": "humanoid"` tomando como base [`examples/humanoid_soldado.json`](examples/humanoid_soldado.json) o [`examples/humanoid_civil.json`](examples/humanoid_civil.json).

### 4. Revisar un `.glb` externo

El harness incluye `review_glb.py` para auditar cualquier `.glb` o `.gltf` de fuentes externas (Meshy, Tripo, Hunyuan3D, Sketchfab) sin modificar el archivo. Renderiza 6 vistas con cuadrícula de escala y reporta triángulos, dimensiones en metros, tamaño en MB, número de huesos y lista de animaciones:

```bash
.venv/bin/python review_glb.py ruta/al/modelo.glb
# Salida por defecto: ../work/revision/<modelo>.png (configurable con --out)
```

---

## Estructura del repositorio

```text
3d-wmodeler/
├── SKILL.md                  # Instrucciones, reglas, checklist visual y límites para el agente
├── scripts/
│   ├── setup_env.py          # Crea scripts/.venv e instala dependencias (CPU, multiplataforma)
│   ├── requirements.txt      # Dependencias científicas y de geometría
│   ├── build_model.py        # CLI principal: JSON Spec -> GLB + preview.png + stats.json
│   ├── review_glb.py         # CLI de inspección visual y métricas para cualquier .glb/.gltf
│   └── sdfmodel/             # Motor determinista (SDF, marching cubes, pyfqmr, xatlas, bake, glTF, render)
├── examples/                 # Plantillas JSON de referencia (props, arma, humanoides)
│   └── previews/             # Hojas de revisión de referencia de cada plantilla
├── docs/                     # Hojas de revisión de muestra usadas en la documentación
├── references/
│   ├── spec.md               # Especificación completa de campos JSON permitidos
│   ├── guia-modelado.md      # Recetas de formas, presupuestos y criterios de diseño
│   ├── uso-en-juego.md       # Integración en Three.js (GLTFLoader, AnimationMixer, SkeletonUtils)
│   └── troubleshooting.md    # Catálogo de errores y avisos del motor
├── specs/                    # Especificaciones JSON del proyecto usuario
└── work/                     # Artefactos temporales, previews y stats (ignorado en git)
```

---

## Demo en producción

Esta skill se utilizó para generar el crupier y elementos de la escena en un juego de **Blackjack 3D en web**:

- **Demo en vivo:** [https://ks-rgcj.vercel.app/table/blackjack/Z62BHZ](https://ks-rgcj.vercel.app/table/blackjack/Z62BHZ)
  *(Proyecto de demostración técnica que funciona únicamente con fichas virtuales; no utiliza dinero real).*

### Evidencia visual

**Jugador Estratega (`humanoid` — 16,858 triángulos, 23 huesos y poses de animación):**

Hoja de revisión generada por `build_model.py` (`--quality final`) para validar silueta, rostro, accesorios acoplados a huesos (lentes), proporciones y deformaciones del rig (`idle`, `walk`, `run`, `aim`, `death`) antes de exportar a Three.js:

![Hoja de revisión del personaje Estratega generada por el motor SDF](docs/estratega_preview.jpg)

**Mesa de Blackjack (`prop` — 14,286 triángulos, 2.48 × 0.84 × 1.48 m):**

Hoja de inspección de 6 vistas con cuadrícula de escala generada con `review_glb.py` a partir del archivo `.glb` desplegado en la escena:

![Hoja de inspección de la mesa de Blackjack generada con review_glb.py](docs/mesa_blackjack_preview.jpg)

---

## Límites conocidos

Las limitaciones del motor están declaradas explícitamente para guiar el comportamiento del agente y fijar expectativas realistas sobre el alcance de la herramienta:

| No soportado | Alternativa recomendada |
|---|---|
| Animar criaturas no humanas (cuadrúpedos, insectos) | Generar como `prop` estático y animar el objeto completo por código, o importar un asset externo con rig y auditarlo con `review_glb.py`. |
| Fotorrealismo facial o parecido con personas reales | Rostro procedural parametrizado mediante `humanoid.face` con diseños propios. |
| Simulación o caída de telas (capas, faldas largas, vestidos) | Piezas rígidas en `parts` acopladas a `Hips` o `Spine` (acompañan el movimiento sin simulación física). |
| Esqueletos de más de 23 huesos (dedos articulados o rig facial) | El rig humanoide es fijo de 23 huesos; no incluye huesos de dedos ni de expresiones faciales. |
| Texto legible o logotipos horneados en texturas | No se generan tipografías ni marcas dentro de las texturas PBR. |
