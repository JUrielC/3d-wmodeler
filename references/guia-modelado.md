# Guía de modelado: cómo lograr que no se vea hecho de cubos

El motor ya se encarga de que las superficies sean continuas, suaves donde deben y con textura. Lo que define si un modelo se ve bien es **qué piezas eliges y cómo las proporcionas**. Esta guía resume las decisiones que más pesan.

## 1. Las 8 reglas de oro

1. **Silueta primero.** Antes de cualquier detalle, las 3–6 formas grandes tienen que leerse como el objeto. Si la silueta en `Perfil` no se reconoce, ningún detalle lo arregla.
2. **Ninguna arista perfectamente filosa.** Los objetos reales tienen bisel. En `box` usa siempre `radius` (1–3 mm en armas y herramientas, 4–10 mm en muebles, 1–3 cm en piezas grandes). En `cylinder` usa `round`. En `extrude` usa `round`.
3. **Las formas orgánicas no son cajas.** Para cuerpos, cojines, rocas, criaturas, comida, plantas: `ellipsoid`, `capsule`, `cone`, `tube` y `lathe` con `smooth`, fundidos con `blend`. Las cajas son para objetos fabricados.
4. **Tres niveles de escala.** Grande (silueta), mediano (refuerzos, marcos, bolsas, aros) y chico (tornillos, ranuras, costuras). Un modelo con un solo nivel se ve de juguete. Uno con los tres se ve "diseñado".
5. **Talla en lugar de pegar.** Ranuras, ventilas, puertas, paneles, bocas, cuencas y agujeros se hacen con `op: "subtract"`. Una ranura de 2–4 mm de profundidad comunica más que una pieza extra.
6. **`blend` según el material.** Entre piezas del mismo material orgánico: 2–5 % del tamaño de la pieza menor. Entre piezas duras o de materiales distintos: 0–3 mm. Un `blend` grande entre dos materiales distintos produce bordes sucios.
7. **Simetría con `mirror`, repetición con `array` y `radial`.** Nunca copies a mano la pieza del otro lado; tornillos, dientes de riel, rayos de rueda y patas se repiten.
8. **Colores apagados y realistas.** Saturación media o baja, sin blanco ni negro puros, `variation` 0.06–0.2 y `grime` 0.3–0.7 para que los rincones se ensucien. El neón solo para luces (`emissive`).

## 2. Qué forma usar

| Necesitas | Forma | Truco |
|---|---|---|
| Tabla, placa, caja, carcasa, mueble | `box` + `radius` | Varias cajas con `blend` 0–3 mm; tallar paneles con restas. |
| Perfil complejo de lado (arma, herramienta, silla, hacha) | `extrude` con `axis: "x"` | Dibuja el perfil en (z, y) en metros y dale `depth` = grosor. |
| Planta compleja (mesa con forma, losa, mostrador en L) | `extrude` con `axis: "y"` | Polígono en (x, z). |
| Cualquier cosa redonda (botella, barril, taza, columna, foco, poste) | `lathe` | Perfil [radio, altura]; `smooth: true`; `thickness` si es hueco y abierto. |
| Cables, tubos, asas, colas, cuernos, ramas, tentáculos | `tube` | `radii` para afinar la punta; `smooth: true` para curvas. |
| Músculo, cojín, roca, cabeza de criatura, fruta | `ellipsoid` (+ `noise`) | Funde 3–8 elipsoides con `blend` generoso. |
| Extremidad, pata, mango redondo | `cone` / `capsule` | `ra` mayor en la base. |
| Aro, borde, llanta, empaque | `torus` | Ponlo en el borde de otra pieza con `blend` pequeño. |
| Casco, cubeta, carcasa hueca | cualquier forma + `shell` | Abre el hueco con una resta. |
| Ranura, agujero, panel, ventila, puerta | cualquier forma con `op: "subtract"` | Pon `material` a la resta para pintar el interior oscuro. |
| Ranura alrededor de una caja (tablas, juntas) | `box` delgada con `op: "subtract"` + `radial` | Una caja de 4–6 mm de alto y ~1.5 cm de fondo pegada a una cara, repetida con `radial: {count: 4}` para las cuatro caras. No restes una caja hueca grande: tallaría el interior completo. |

## 3. Proporciones de referencia (metros)

| Objeto | Medidas típicas |
|---|---|
| Puerta | 0.90 × 2.05 × 0.04; manija a 1.0 m |
| Silla | asiento a 0.45, respaldo hasta 0.90, asiento 0.45 × 0.45 |
| Mesa / escritorio | alto 0.74–0.76; escritorio 1.2–1.6 × 0.6–0.8 |
| Barril de 200 L | Ø 0.58 × 0.88 |
| Caja de madera | 0.5–0.8 por lado; tablas de 2 cm |
| Caja de munición | 0.30 × 0.19 × 0.15 |
| Pistola | largo 0.18–0.22, alto 0.13–0.15, grosor 0.03 |
| Rifle | largo 0.85–1.0; cañón Ø 15–20 mm; cargador 0.02 de grosor |
| Cuchillo | 0.25–0.30; hoja 3–4 mm |
| Lámpara de techo | pantalla Ø 0.3–0.45 |
| Botella | Ø 0.07–0.08 × 0.25–0.30 |
| Escalón | huella 0.28, contrahuella 0.17 |
| Coche compacto | 4.0 × 1.5 × 1.75 (largo, alto, ancho) |

## 4. Presupuestos

| Tipo | `triangles` | `texture` | `resolution` |
|---|---|---|---|
| Prop chico (botella, caja de munición) | 1500–4000 | 512 | 190 |
| Prop mediano (silla, barril, caja, lámpara) | 4000–9000 | 1024 | 190 |
| Mueble grande o máquina | 8000–15000 | 1024–2048 | 220 |
| Arma en primera persona | 7000–14000 | 1024–2048 | 280–350 |
| Arma en manos de enemigos | 3000–6000 | 512–1024 | 220 |
| Personaje / enemigo | 14000–20000 | 2048 | (plantilla) |
| Jefe | 20000–30000 | 2048 | (plantilla) |

Si una pieza chica se pierde, no subas todo el modelo: muévela a un `group` con `voxel` pequeño (por ejemplo 0.0015 para una mira o un gatillo).

## 5. Recetas

**Arma de fuego (vista lateral):** `extrude` (axis x) para receptor, culata, empuñadura y cargador → `cylinder` con `rot: [90,0,0]` para cañón y bocacha → `box` para riel + `array` de dientes → restas para ventana de expulsión, ranuras del guardamanos y ánima → `tube` para el guardamonte. Pivote `none` con la empuñadura en el origen, apuntando a +Z. Dos o tres materiales: metal oscuro, polímero, y opcional un acento.

**Mueble:** cajas con `radius` 5–10 mm. Patas como `cone` con `ra` ≠ `rb` (afinan hacia el piso) o `box` angostas. Agrega un faldón o travesaño (forma mediana) y tornillos o vetas (chico).

**Contenedor redondo:** `lathe` con 5–8 puntos y `smooth`, aros con `torus`, tapa hundida con una resta, tapón con un cilindro chico.

**Roca:** 3–6 `ellipsoid` fundidos con `blend` grande (20–40 % del tamaño) + `noise` (amp 2–4 % del tamaño, scale 3–6) + `shading: "smooth"`. Material con `pattern: noise`.

**Árbol simple:** tronco `tube` (`radii` decrecientes, 3–5 puntos con curva) + ramas `tube` + copa de 4–8 `ellipsoid` con `noise` en otro material.

**Criatura (estática):** cuerpo de elipsoides, cuello y cola con `tube`, patas con `cone`, ojos como `sphere` en un `group` aparte con material de patrón `eye`. `shading: "smooth"`.

**Accesorios de un humanoide:** casco = `ellipsoid` con `shell` + resta horizontal debajo de la frente, en `group: "hair"` y `bone: "Head"`. Chaleco = `box` grande con `radius` ~0.08 y `bind: "smooth"` sobre `Spine2`. Bolsas = `box` chicas con `array`. Mochila = `box` con `radius` en `Spine2` hacia −Z. Arma en mano = modelo aparte, pegado al hueso `RightHand` desde el código (ver uso-en-juego.md).

## 6. Errores típicos

| Error | Por qué pasa | Arreglo |
|---|---|---|
| "Parece de bloques" | Solo cajas sin bisel ni detalle | `radius`, formas medianas, restas, `lathe` para lo redondo. |
| "Parece de plastilina" | `blend` demasiado grande o todo con elipsoides | Baja `blend`; usa `box`/`extrude` en lo fabricado. |
| Detalles que desaparecen | Más delgados que 2 celdas de la rejilla | Engrosar o `group` con `voxel` menor. |
| La resta no se ve | La pieza restada está antes en la lista o en otro grupo | Ponla después de lo que talla y en el mismo grupo. |
| Material equivocado en una zona | Dos piezas con material distinto compiten en la misma superficie | Separa más las piezas, baja `blend` o pon material a la resta. |
| Medidas raras | Mezclaste diámetros y radios | `radius`/`radii` son radios; `size` son medidas completas. |
| Arma "al revés" en el juego | three.js mira a −Z | Gira el modelo `rotation.y = Math.PI` en la vista en primera persona. |
