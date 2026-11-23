---
name: modelador-3d
description: Crea los modelos 3D del juego (personajes, enemigos, NPCs, armas, props, muebles, objetos y piezas de escenario) como archivos .glb con formas orgánicas, texturas, esqueleto y animaciones, para que nada se vea hecho de cubos tipo Roblox. Úsala siempre que haya que crear, rediseñar o cambiar un personaje, enemigo, arma u objeto 3D, cuando un modelo se vea cuadrado, de bloques o "de Roblox", o cuando el código esté armando personajes u objetos con BoxGeometry, CapsuleGeometry u otras primitivas. También sirve para revisar un .glb que venga de otra fuente (Meshy, Tripo, Hunyuan3D, Sketchfab).
---

# Modelador 3D (SDF → GLB)

Esta skill construye modelos 3D reales a partir de una especificación JSON. Las piezas se describen como formas matemáticas (esferas, elipsoides, cápsulas, cajas biseladas, sólidos de revolución, perfiles extruidos, tubos) que **se funden de forma suave entre sí**. El motor las convierte en una malla continua, la simplifica a un presupuesto de triángulos, le hornea una textura (color, rugosidad/metal, oclusión ambiental, patrones) y escribe un `.glb` listo para three.js. Los personajes salen con esqueleto de 23 huesos y animaciones `idle`, `walk`, `run`, `aim` y `death`.

**Tú no escribes geometría.** Diseñas las piezas en un JSON, ejecutas un script, miras la hoja de revisión y ajustas valores.

## Reglas que no se rompen

1. **Nada de primitivas en el código del juego para personajes u objetos visibles.** No uses `BoxGeometry`, `CapsuleGeometry`, `SphereGeometry`, `CylinderGeometry` ni grupos de `Mesh` para representar personas, enemigos, armas, muebles o props. Todo eso sale como `.glb` de esta skill y se carga con `GLTFLoader` (ver [references/uso-en-juego.md](references/uso-en-juego.md)). Solo se permiten primitivas para: piso, paredes y techos del nivel, colisionadores invisibles, partículas y ayudas de depuración.
2. **No edites a mano** los archivos de `scripts/sdfmodel/` ni los `.glb`. Si algo sale mal, corrige la especificación. Si un `ERROR:` dice qué campo falla, arregla ese campo.
3. **No inventes campos.** Solo existen los de [references/spec.md](references/spec.md). Si piden algo que no se puede, dilo y ofrece lo más cercano.
4. **Siempre construye primero en `draft` y mira la hoja de revisión** (`work/<id>/preview.png`) con tus propios ojos. Lee los `AVISO:`. No digas que terminaste sin haber visto la imagen de la versión `final`.
5. **Medidas reales en metros.** Y hacia arriba, el frente del modelo mira a **+Z**, la izquierda del personaje es +X. Una puerta mide ~2.05 m, una silla ~0.9 m, un rifle ~0.9–1.0 m, una persona 1.55–1.90 m.
6. **Para personas usa `"type": "humanoid"`**. No armes humanos pieza por pieza con `parts`: la plantilla ya trae anatomía, ropa, esqueleto, pesos y animaciones. Las `parts` en un humanoide son para accesorios (casco, chaleco, mochila, armadura, máscara, cuernos).
7. No reproduzcas personajes, logotipos ni armas de marcas o franquicias existentes, ni el parecido de personas reales. Crea diseños propios.

## Paso 0 — Preparar el entorno (solo la primera vez)

```bash
cd .agents/skills/modelador-3d/scripts      # o donde esté instalada la skill
python setup_env.py
```

Crea `scripts/.venv` (Python 3.10–3.13) e instala numpy, scipy, scikit-image, pyfqmr, xatlas, pillow y trimesh. No necesita GPU, navegador ni claves de API; funciona igual en Windows, macOS y Linux. En el resto de la guía `PY` es el Python del entorno:

- Windows: `.venv\Scripts\python.exe`
- macOS/Linux: `.venv/bin/python`

## Paso 1 — Clasifica la petición

| Caso | Ejemplos | Qué haces |
|---|---|---|
| **A. Persona** (enemigo, NPC, aliado, jefe) | "un soldado enemigo", "una científica con bata", "zombi" | Spec `humanoid`. Parte de `examples/humanoid_soldado.json` o `humanoid_civil.json`. Accesorios con `parts` + `bone`. |
| **B. Objeto, arma o prop** | "una caja de munición", "una pistola", "un escritorio", "una lámpara", "una roca" | Spec `prop` armada con `parts`. Lee [references/guia-modelado.md](references/guia-modelado.md) antes de diseñar. |
| **C. Variante** | "el mismo soldado pero con uniforme urbano", "barril rojo" | Copia la spec, cambia el `id` y lo que pidan (colores, patrón, accesorios). |
| **D. Modelo externo** | "revisa este GLB de Meshy" | `PY review_glb.py ruta/modelo.glb` y revisa la hoja igual que en el Paso 4. |
| **E. Criatura no humana** | "un perro mutante", "un dron" | Prop estático con `parts` (tubos, elipsoides, `noise`). Advierte que no lleva esqueleto ni animaciones; un dron o torreta se anima por código moviendo el modelo completo. |

## Paso 2 — Diseña antes de escribir

Escribe primero (para ti) una lista jerárquica de piezas, de lo grande a lo chico:

1. **Silueta (3–6 formas grandes).** Es lo que se reconoce a 20 m. Un rifle es receptor + cañón + culata + cargador + empuñadura; una silla es asiento + respaldo + 4 patas.
2. **Formas medianas** que dan carácter: guardamanos, travesaños, marcos, refuerzos, bolsas del chaleco.
3. **Detalles** que se ven de cerca: ranuras (restas), tornillos (`radial`/`array`), costuras, aros, biseles.

Para cada pieza decide forma, medidas reales, material y cómo se une (`blend` suave para orgánico, `0` o casi 0 para piezas duras de distinto material). Las recetas, presupuestos y errores típicos están en [references/guia-modelado.md](references/guia-modelado.md).

## Paso 3 — Escribe la especificación

Crea `specs/<id>.json`. El `id` solo admite minúsculas, números y `_`. Estructura mínima de un prop:

```json
{
  "id": "barril_metalico",
  "type": "prop",
  "triangles": 5000,
  "expect": { "height": 0.88 },
  "materials": {
    "pintura": { "color": "#3f5a46", "roughness": 0.55, "metalness": 0.35, "variation": 0.12, "grime": 0.6 }
  },
  "parts": [
    { "name": "cuerpo", "shape": "lathe", "smooth": true, "material": "pintura",
      "profile": [[0.27, 0.0], [0.29, 0.22], [0.30, 0.44], [0.29, 0.66], [0.27, 0.88]] }
  ]
}
```

Ejemplos completos en `examples/`: `prop_barril.json`, `prop_caja.json`, `prop_lampara.json`, `arma_rifle.json`, `humanoid_soldado.json`, `humanoid_civil.json`. Úsalos como plantilla.

## Paso 4 — Construir y revisar

```bash
PY build_model.py --spec ../specs/<id>.json --quality draft --sandbox
```

`draft` tarda segundos y escribe solo en `work/<id>/`. Cuando la hoja se vea bien:

```bash
PY build_model.py --spec ../specs/<id>.json --quality final
```

`final` escribe `public/models/<id>.glb` en el repo (cambia la carpeta con `--out-dir`) y regenera `work/<id>/preview.png`, `work/<id>/stats.json` y `work/<id>/textura_color.png`.

**Abre `work/<id>/preview.png` y verifica todo:**

- [ ] La silueta se reconoce en las vistas lejanas (frente, 3/4, perfil). Nada parece un bloque ni un montón de cajas.
- [ ] Medidas correctas: compara con la cuadrícula del piso (el tamaño de celda viene al pie) y con `size_m` del título.
- [ ] Las piezas que deben tocarse se tocan; nada flota ni atraviesa donde no debe.
- [ ] Los materiales caen donde deben y los colores se ven como el material real (nada neón salvo luces o pantallas).
- [ ] Sin agujeros, picos ni zonas derretidas. Los detalles chicos se ven nítidos y no como manchas.
- [ ] Personajes: cara proporcionada, manos con dedos, ropa correcta. En `Caminar`, `Correr`, `Apuntar` y `Muerte` la malla se dobla sin romperse.
- [ ] Ningún `AVISO:` pendiente, o tienes claro por qué se puede ignorar.

## Paso 5 — Iterar

| Síntoma en la hoja | Ajuste |
|---|---|
| Se ve demasiado simple o "de juguete" | Faltan formas medianas y detalles: agrega biseles (`radius`, `round`), ranuras con `op: "subtract"`, aros, tornillos. |
| Uniones como plastilina | Baja `blend` (orgánico 1–5 % del tamaño de la pieza; duro 0–3 mm). |
| Piezas separadas o con huecos | Encímalas 1–5 mm o sube `blend`. |
| Detalle borroso, deforme o que desaparece | Engrósalo, sube `resolution` o mételo en un grupo con `voxel` menor. |
| Caras torcidas o facetadas | Sube `triangles`. En props duros usa `"shading": "hard"`. |
| Color plano o de plástico | Sube `variation` (0.08–0.2), `grime` y ajusta `roughness`. Usa `pattern`. |
| Personaje: proporciones raras | `humanoid.build`, `proportions` (0.6–1.6), `height`, `face`. |

Vuelve a construir en `draft` después de cada cambio. Máximo 5 iteraciones; si no se logra, explica qué lo limita.

## Paso 6 — Usarlo en el juego

Sigue [references/uso-en-juego.md](references/uso-en-juego.md): carga con `GLTFLoader`, reproduce animaciones con `AnimationMixer`, clona enemigos con `SkeletonUtils.clone`, pon el arma en el hueso `RightHand` y orienta el arma de la vista en primera persona. Si el juego ya tiene personajes u objetos hechos con primitivas, reemplázalos por el `.glb` y borra el código de geometría viejo.

## Límites (dilo con claridad si te lo piden)

| No soportado | Alternativa |
|---|---|
| Animar criaturas no humanas (cuadrúpedos, insectos) | Modelo estático; animar por código el objeto entero, o usar un generador externo con rig y revisarlo con `review_glb.py`. |
| Fotorrealismo de cara de una persona concreta | Rostro procedural ajustable con `humanoid.face`; nunca el parecido de alguien real. |
| Telas con caída (capas, faldas largas, vestidos) | `parts` con elipsoides/cajas rígidas unidas a `Hips`/`Spine`; se mueven con el cuerpo pero sin simulación. |
| Más de 23 huesos (dedos, cara) | No hay huesos de dedos ni de cara. |
| Texto legible o logotipos en texturas | No se generan. |

## Archivos

- `scripts/build_model.py`: construye un modelo desde una spec. `scripts/review_glb.py`: hoja de revisión de cualquier GLB. `scripts/setup_env.py`: entorno.
- `scripts/sdfmodel/`: el motor (no lo edites).
- `examples/`: plantillas; `examples/previews/` muestra cómo se ve la hoja de revisión de cada una (úsalas como referencia de calidad mínima). `specs/`: las especificaciones del juego. `work/`: temporales y hojas (no se versiona).
- [references/spec.md](references/spec.md): todos los campos. [references/guia-modelado.md](references/guia-modelado.md): cómo diseñar piezas que se vean bien. [references/uso-en-juego.md](references/uso-en-juego.md): three.js. [references/troubleshooting.md](references/troubleshooting.md): errores y avisos.
