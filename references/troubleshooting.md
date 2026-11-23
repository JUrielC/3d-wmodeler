# Errores y avisos

## `ERROR:` (la construcción se detiene)

| Mensaje | Qué hacer |
|---|---|
| `campos desconocidos ...` | Quitaste o escribiste mal un campo. Revisa el nombre exacto en spec.md. |
| `... no es un color válido` | Usa `"#RRGGBB"`. |
| `material "X" no está definido` | Agrega `X` a `materials` o corrige el nombre. |
| `la primera parte ... debe ser op "union"` | En cada grupo, la primera pieza no puede ser una resta. Reordena. |
| `no quedó ningún volumen` | Todo se restó o las piezas son más delgadas que la rejilla. Revisa las restas y los tamaños. |
| `radius: debe estar entre 0 y ...` | El redondeo no puede superar la mitad de la medida más chica de la caja. |
| `bone: "X" no existe` | Usa uno de los 23 huesos listados en spec.md. |
| `no existe la especificación` | Ruta mal escrita. Las rutas son relativas a la carpeta desde donde ejecutas. |
| `ModuleNotFoundError` | No estás usando el Python del entorno: ejecuta con `PY` (ver SKILL.md) o corre `setup_env.py`. |

## `AVISO:` (el modelo se construyó, pero revisa)

| Aviso | Qué significa | Arreglo |
|---|---|---|
| `"X" mide N mm de grosor y el detalle ... es M mm` | La pieza es tan delgada como la rejilla: puede verse deforme o desaparecer. | Engrósala, sube `resolution` o ponla en un `group` con `voxel` menor (≈ un tercio de su grosor). |
| `"X" quedó como pieza separada` | No toca al resto: en el juego se verá flotando. | Encímala 1–5 mm o sube `blend`. Si es intencional (un foco dentro de una pantalla), ignóralo. |
| `"X" no se ve` | Quedó enterrada dentro de otra pieza o la borró una resta. | Muévela hacia afuera, hazla más grande o revisa el orden de las restas. |
| `width/height/depth esperado ...` | Las medidas no coinciden con `expect`. | Corrige tamaños o posiciones. |
| `la rejilla era demasiado grande` | El modelo es grande y se bajó el detalle automáticamente. | Separa las zonas finas en grupos con `voxel` propio. |
| `el color ... es casi puro/neón` | Material poco realista. | Baja saturación y brillo; usa `emissive` si debe brillar. |
| `(xN)` al final | El mismo aviso para N copias de un `array`/`radial`/`mirror`. | Arregla la pieza original. |

## Problemas visuales

| Se ve | Causa probable | Arreglo |
|---|---|---|
| Bordes de material dentados | Dos materiales en piezas fundidas con `blend` grande | `blend` 0–3 mm entre materiales distintos. |
| Superficie plana con "arrugas" | Muy pocos triángulos para tanto detalle | Sube `triangles` o usa `"shading": "hard"`. |
| Todo se ve oscuro en el juego | Falta luz de entorno | `scene.environment` con `RoomEnvironment` (uso-en-juego.md). |
| Metal negro | Igual que arriba | Igual que arriba. |
| El personaje desaparece al animar | Frustum culling de mallas con piel | `o.frustumCulled = false`. |
| Arma al revés en primera persona | La cámara mira a −Z | `rotation.y = Math.PI`. |
| El modelo flota o se hunde | Pivote | Props: `"pivot": "bottom"`. Revisa que nada sobresalga por debajo. |
| Tarda mucho | `final` con textura 2048 y muchos triángulos | Itera en `draft`; usa `final` solo al final. |
