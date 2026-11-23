# Especificación del modelo (JSON)

Unidades: **metros** y **grados**. Ejes: Y arriba, el frente mira a **+Z**, +X es la izquierda del personaje (la derecha de quien lo mira de frente).

## Raíz

| Campo | Tipo | Obligatorio | Descripción |
|---|---|---|---|
| `id` | texto | sí | Minúsculas, números y `_`. Nombre del archivo `.glb`. |
| `name` | texto | no | Nombre visible (va en la hoja y en `extras` del GLB). |
| `type` | `"prop"` \| `"humanoid"` | no (`prop`) | `humanoid` usa la plantilla de persona con esqueleto y animaciones. |
| `materials` | objeto | sí en props | Materiales por nombre. En humanoides sobrescribe o agrega materiales. |
| `parts` | lista | sí en props | Piezas del modelo (en humanoides: accesorios). |
| `groups` | objeto | no | Ajustes por grupo de piezas (ver abajo). |
| `humanoid` | objeto | en humanoides | Parámetros de la persona (ver abajo). |
| `triangles` | número | no | Presupuesto final de triángulos. Por defecto 8000 (prop) / 16000 (humanoide). `draft` usa la mitad. |
| `resolution` | número | no | Detalle del mallado: celdas a lo largo de la medida más larga (por defecto 190 en `final`). Súbelo (250–350) para armas y objetos con detalles finos. |
| `texture` | 256–4096 | no | Lado de la textura horneada. Por defecto 1024 (prop) / 2048 (humanoide). |
| `shading` | `"auto"` \| `"hard"` \| `"smooth"` | no | `hard` marca más las aristas (máquinas, muebles); `smooth` todo suave (rocas, criaturas, frutas). |
| `pivot` | `"bottom"` \| `"center"` \| `"none"` | no | Dónde queda el origen. `bottom` (props): centrado y apoyado en y=0. `none`: respeta tus coordenadas (armas, lámparas colgantes, humanoides). |
| `expect` | `{width, height, depth}` | no | Medidas esperadas en metros; avisa si el resultado se desvía más de 8 %. |
| `seed` | número | no | Cambia la variación aleatoria de color. |
| `notes`, `comment` | texto | no | Notas libres (se ignoran). |

## Materiales

```json
"materials": {
  "metal": { "color": "#2c2e31", "roughness": 0.38, "metalness": 0.75, "variation": 0.06, "grime": 0.5 }
}
```

| Campo | Rango | Descripción |
|---|---|---|
| `color` | `"#RRGGBB"` | Color base (sRGB). Evita blancos y negros puros: usa `#e9e7e2` y `#161616`. |
| `roughness` | 0–1 (0.7) | 0 espejo, 1 mate. Metal pulido 0.2–0.35, pintura 0.45–0.6, tela/madera 0.8–0.9. |
| `metalness` | 0–1 (0) | 0 dieléctrico, 0.7–1 metal desnudo. |
| `variation` | 0–1 (0.08) | Variación de color de baja frecuencia (manchas, desgaste). |
| `noiseScale` | número (12) | Frecuencia de esa variación (ciclos por metro). |
| `grime` | 0–1 (0.2) | Cuánto oscurecen los rincones y uniones (suciedad acumulada). |
| `ao` | 0–1 (1) | Fuerza de la oclusión ambiental horneada. |
| `emissive` | `"#RRGGBB"` | Hace que el material emita luz (focos, pantallas, ojos de robot). |
| `emissiveStrength` | número (1) | Intensidad de la emisión (2–6 para focos). |
| `pattern` | objeto | Patrón horneado en la textura (ver tabla). |

**Patrones** (`pattern.type`):

| Tipo | Campos | Uso |
|---|---|---|
| `stripes` | `color2`, `scale`, `axis` (`x`/`y`/`z`), `width` (0–1) | Rayas de tela, señalización, cintas. |
| `checks` | `color2`, `scale` | Cuadros, franela. |
| `camo` | `color2`, `color3`, `scale` | Camuflaje. |
| `spots` | `color2`, `scale` | Manchas, óxido, moho. |
| `noise` | `color2`, `scale` | Vetas irregulares (madera, piedra, tierra). |
| `gradient` | `color2`, `axis`, `from`, `to` | Degradado (suciedad hacia abajo, punta quemada). |
| `eye` | `iris`, `pupil`, `irisAngle`, `pupilAngle` | Ojo: iris y pupila mirando a +Z local de la pieza. |

## Piezas (`parts`)

Cada pieza es un objeto con una `shape` y campos comunes. El orden importa: las restas e intersecciones afectan a lo que ya está arriba en la lista (dentro del mismo grupo).

### Campos comunes

| Campo | Descripción |
|---|---|
| `name` | Nombre (aparece en los avisos). Úsalo siempre. |
| `shape` | `sphere`, `ellipsoid`, `box`, `cylinder`, `cone`, `capsule`, `torus`, `lathe`, `extrude`, `tube`. |
| `material` | Nombre de un material. Las restas pueden tener material: pinta la superficie tallada (interior de un hueco). |
| `op` | `union` (por defecto), `subtract` (tallar), `intersect` (recortar). |
| `blend` | Radio de fusión suave con lo anterior, en metros. 0 = unión dura. |
| `pos` | `[x, y, z]` posición. En humanoides con `bone` es relativa a la articulación de ese hueso. |
| `rot` | `[rx, ry, rz]` en grados (orden X, luego Y, luego Z). |
| `scale` | Escala uniforme (para estirar usa `ellipsoid` o `box`). |
| `mirror` | `"x"`, `"y"` o `"z"`: agrega la copia en espejo (pares simétricos: orejas, ruedas, hombreras). |
| `array` | `{"count": 5, "step": [0, 0, 0.04]}`: repite en línea. |
| `radial` | `{"count": 8, "axis": "y", "center": [0, 0, 0]}`: repite alrededor de un eje. |
| `shell` | Grosor: vuelve hueca la forma (cascos, cubetas, tubos). Combínalo con una resta para abrirla. |
| `inflate` | Engorda la forma (metros). |
| `noise` | `{"amp": 0.004, "scale": 25, "octaves": 3, "seed": 0}`: deforma la superficie (rocas, abolladuras, tela). `scale` es relativo a la forma local. |
| `group` | Grupo de mallado (por defecto `main`). Piezas de grupos distintos no se funden entre sí. |
| `bands` | `[[0.45, "tela"], [1.0, "piel"]]`: cambia de material a lo largo de la pieza (t de 0 a 1). Funciona solo en `cone`/`capsule`, o en otras formas si das `bandAxis`. |
| `bandAxis` | `[[x,y,z], [x,y,z]]`: eje local para `bands` en formas que no son cono. |
| `bone` | Solo humanoides: hueso al que se pega la pieza (y origen de `pos`). |
| `bind` | Solo humanoides: `rigid` (por defecto, se mueve con un solo hueso: cascos, armas, placas) o `smooth` (se dobla con el cuerpo: chalecos, rodilleras grandes). |

### Formas

| `shape` | Campos | Notas |
|---|---|---|
| `sphere` | `radius` | |
| `ellipsoid` | `radii: [rx, ry, rz]` | La forma orgánica más útil: músculos, cojines, cascos, rocas. |
| `box` | `size: [w, h, d]`, `radius` | `size` son medidas completas. `radius` redondea aristas: **úsalo siempre** (1–5 mm en objetos chicos, 1–2 cm en muebles). |
| `cylinder` | `radius`, `height`, `round` | Eje Y. Para acostarlo: `rot: [90, 0, 0]` (eje Z) o `[0, 0, 90]` (eje X). |
| `cone` | `a`, `b`, `ra`, `rb` | Cono redondeado entre los puntos a y b (locales a `pos`). Extremidades, patas, cuernos cortos. |
| `capsule` | `a`, `b`, `radius` | Igual que cone con radio único. |
| `torus` | `major`, `minor` | Dona en el plano XZ: aros, bordes, llantas, asas. |
| `lathe` | `profile: [[radio, altura], ...]`, `smooth`, `thickness` | Sólido de revolución alrededor de Y, perfil de abajo hacia arriba. `smooth: true` lo suaviza. Con `thickness` es una superficie abierta de ese grosor (pantallas, tazones, campanas, embudos). Botellas, barriles, jarrones, focos, columnas. |
| `extrude` | `polygon: [[u, v], ...]`, `depth`, `axis`, `round`, `smooth` | Perfil 2D extruido. `axis: "x"` → polígono en (z, y), vista de lado (armas, herramientas, sillas de perfil). `axis: "y"` → polígono en (x, z), vista de planta (cubiertas, losas). `axis: "z"` → polígono en (x, y), vista de frente. `round` bisela los bordes. |
| `tube` | `points: [[x,y,z], ...]`, `radius` o `radii`, `smooth` | Cadena de conos: cables, tuberías, asas, colas, tentáculos, cuernos curvos, ramas. |

## Grupos (`groups`)

```json
"groups": { "detalle": { "voxel": 0.0015, "priority": 1.5 } }
```

- `voxel`: tamaño de celda en metros para ese grupo (más chico = más detalle). Útil para piezas pequeñas dentro de un modelo grande (gatillo, mira, botones, ojos de criatura).
- `priority`: cuánta parte del presupuesto de triángulos y de la textura recibe (por defecto 1).

Las piezas de grupos distintos **no se funden** y las restas de un grupo no tallan a otro. Para que no se note la unión, encima ligeramente las piezas.

## Humanoide (`humanoid`)

```json
"humanoid": {
  "height": 1.78, "sex": "male", "build": "athletic", "style": "realistic",
  "skin": "#b8876a",
  "proportions": { "shoulders": 1.05, "head": 1.0 },
  "face": { "jaw": 1.1, "brow": 1.2, "nose": 1.0, "lips": 1.0, "ears": 1.0, "cheeks": 1.0, "eyeColor": "#3b2a1c" },
  "hair": { "style": "short", "color": "#231a14", "volume": 1.0 },
  "beard": "none",
  "outfit": {
    "top": { "type": "longsleeve", "color": "#4b5240", "sleeves": "long" },
    "bottom": { "type": "pants", "color": "#474d3c" },
    "shoes": { "type": "boots", "color": "#2a241e", "sole": "#141312" },
    "gloves": { "color": "#22211f" },
    "belt": { "color": "#2b2a24" }
  }
}
```

| Campo | Valores |
|---|---|
| `height` | 0.5–3.5 m (adultos 1.55–1.90) |
| `sex` | `male`, `female` |
| `build` | `slim`, `average`, `athletic`, `heavy` |
| `style` | `realistic` (7.5 cabezas), `heroic` (8 cabezas), `stylized` (6.2 cabezas, manos y ojos más grandes) |
| `armAngle` | 10–80 (45): ángulo de los brazos en la pose de reposo |
| `skin` | color de piel |
| `proportions` | `head`, `shoulders`, `chest`, `waist`, `hips`, `arms`, `legs`, `neck`, `hands` (0.6–1.6) y `belly` (0–1.5) |
| `face` | `nose`, `jaw`, `brow`, `ears`, `cheeks`, `lips` (0.5–1.6), `eyeColor` |
| `hair.style` | `none`, `buzz`, `short`, `medium`, `long`, `ponytail`, `bun` |
| `hair.volume` | 0.5–2 |
| `beard` | `none`, `short`, `full` |
| `outfit.top.type` | `none`, `tshirt`, `tanktop`, `longsleeve`, `jacket` |
| `outfit.top.sleeves` | `none`, `short`, `elbow`, `long` |
| `outfit.bottom.type` | `pants`, `shorts`, `none` |
| `outfit.shoes.type` | `boots`, `sneakers`, `shoes`, `barefoot` |
| `outfit.gloves` | `{ "color": ... }` o `false` |
| `outfit.belt` | `{ "color": ... }` o `false` |

**Materiales de la plantilla** (puedes sobrescribirlos en `materials` con el mismo nombre, por ejemplo para poner camuflaje en `top`): `skin`, `lips`, `eye`, `hair`, `top`, `bottom`, `shoes`, `sole`, `gloves`, `belt`.

**Huesos** (nombres estilo Mixamo, sin prefijo): `Hips`, `Spine`, `Spine1`, `Spine2`, `Neck`, `Head`, `HeadTop_End`, `LeftShoulder`, `LeftArm`, `LeftForeArm`, `LeftHand`, `RightShoulder`, `RightArm`, `RightForeArm`, `RightHand`, `LeftUpLeg`, `LeftLeg`, `LeftFoot`, `LeftToeBase`, `RightUpLeg`, `RightLeg`, `RightFoot`, `RightToeBase`.

**Articulaciones de referencia** para colocar accesorios con `bone` (persona de 1.80 m, realista): `Head` está en la base del cráneo; la coronilla queda ~0.22 m arriba y el centro de la cabeza ~0.10 m arriba. `Spine2` es el centro del pecho; la parte delantera del torso queda ~0.12–0.14 m hacia +Z. `Hips` es la pelvis (~0.98 m del piso). `LeftLeg`/`RightLeg` son las rodillas. `LeftHand`/`RightHand` son las muñecas.

**Animaciones incluidas**: `idle` (2.4 s, bucle), `walk` (1.05 s, bucle), `run` (0.68 s, bucle), `aim` (2 s, bucle; sosteniendo un arma larga al hombro derecho), `death` (1.3 s, sin bucle).

## Salida

- `public/models/<id>.glb` (o `--out-dir`, o `work/<id>/<id>.glb` con `--sandbox`): una malla, un material PBR con texturas de color, rugosidad/metal y emisión, normales y, en humanoides, piel + animaciones.
- `work/<id>/preview.png`: hoja de revisión. `work/<id>/stats.json`: triángulos, medidas, grupos, avisos. `work/<id>/textura_color.png`: la textura de color horneada.
