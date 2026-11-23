# Usar los modelos en el juego (three.js)

Los `.glb` siguen el estándar glTF 2.0: una malla, un material PBR con texturas (color, rugosidad/metal y emisión si aplica) y, en humanoides, esqueleto + animaciones `idle`, `walk`, `run`, `aim`, `death`. Están validados con el validador oficial de Khronos.

## Cargar un prop

```js
import * as THREE from 'three';
import { GLTFLoader } from 'three/addons/loaders/GLTFLoader.js';

const loader = new GLTFLoader();
const gltf = await loader.loadAsync('/models/barril_metalico.glb');
const barril = gltf.scene;
barril.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.receiveShadow = true; } });
barril.position.set(2, 0, -4);     // el origen está en la base (pivot "bottom")
scene.add(barril);
```

Para muchas copias del mismo prop usa `barril.clone()`: comparte geometría y textura.

## Iluminación: imprescindible para metales

Sin mapa de entorno, los materiales metálicos se ven negros. Agrega uno una sola vez:

```js
import { RoomEnvironment } from 'three/addons/environments/RoomEnvironment.js';
const pmrem = new THREE.PMREMGenerator(renderer);
scene.environment = pmrem.fromScene(new RoomEnvironment(), 0.04).texture;
renderer.outputColorSpace = THREE.SRGBColorSpace;   // valor por defecto desde r152
renderer.toneMapping = THREE.ACESFilmicToneMapping;
```

## Enemigos y NPCs con animación

Clona con `SkeletonUtils` (un `clone()` normal rompe el esqueleto):

```js
import * as SkeletonUtils from 'three/addons/utils/SkeletonUtils.js';

const base = await loader.loadAsync('/models/soldado_enemigo.glb');

function crearEnemigo(pos) {
  const model = SkeletonUtils.clone(base.scene);
  model.traverse((o) => { if (o.isMesh) { o.castShadow = true; o.frustumCulled = false; } });
  model.position.copy(pos);
  scene.add(model);

  const mixer = new THREE.AnimationMixer(model);
  const actions = {};
  for (const clip of base.animations) actions[clip.name] = mixer.clipAction(clip);
  actions.death.setLoop(THREE.LoopOnce, 1);
  actions.death.clampWhenFinished = true;

  let current = actions.idle;
  current.play();
  function play(name, fade = 0.25) {
    const next = actions[name];
    if (!next || next === current) return;
    next.reset().fadeIn(fade).play();
    current.fadeOut(fade);
    current = next;
  }
  return { model, mixer, play };
}

// en el bucle del juego:
// enemigo.mixer.update(delta);
// enemigo.play('walk' | 'run' | 'aim' | 'death' | 'idle');
```

`frustumCulled = false` evita que una malla con piel desaparezca en los bordes de la pantalla cuando la animación la saca de su caja original.

El personaje mira a **+Z**. Para que mire hacia un objetivo: `model.lookAt(objetivo.x, model.position.y, objetivo.z)` funciona directo porque `lookAt` orienta +Z hacia el punto en los objetos que no son cámaras.

## Arma en la mano de un enemigo

Los huesos se llaman como en Mixamo, sin prefijo. Pega el arma al hueso de la mano derecha:

```js
const rifle = (await loader.loadAsync('/models/rifle_asalto.glb')).scene;
const mano = model.getObjectByName('RightHand');
const arma = rifle.clone();
arma.position.set(0.0, -0.05, 0.03);     // ajusta viendo la animación "aim"
arma.rotation.set(0.2, 0.25, 0);
mano.add(arma);
```

El rifle tiene la empuñadura en su origen y apunta a +Z. Ajusta posición y rotación con la animación `aim` en pantalla hasta que la mano quede en la empuñadura y el cañón apunte al frente.

## Arma en primera persona (viewmodel)

La cámara de three.js mira a −Z y el arma está modelada apuntando a +Z: gírala 180°.

```js
const vista = rifle.clone();
vista.rotation.y = Math.PI;
vista.position.set(0.16, -0.17, -0.38);   // derecha, abajo, adelante de la cámara
vista.traverse((o) => { if (o.isMesh) { o.castShadow = false; o.renderOrder = 10; } });
camera.add(vista);
scene.add(camera);   // la cámara debe estar en la escena para que se dibujen sus hijos
```

Si el arma atraviesa paredes, dibújala en una segunda pasada (otra escena con su propia cámara y `renderer.autoClear = false`) o baja `camera.near` a 0.01.

## React Three Fiber

```jsx
import { useGLTF, useAnimations } from '@react-three/drei';
import { useEffect, useMemo, useRef } from 'react';
import { SkeletonUtils } from 'three-stdlib';

function Soldado({ accion = 'idle', ...props }) {
  const group = useRef();
  const { scene, animations } = useGLTF('/models/soldado_enemigo.glb');
  const clone = useMemo(() => SkeletonUtils.clone(scene), [scene]);
  const { actions } = useAnimations(animations, group);
  useEffect(() => {
    actions[accion]?.reset().fadeIn(0.25).play();
    return () => actions[accion]?.fadeOut(0.25);
  }, [accion, actions]);
  return <primitive ref={group} object={clone} {...props} />;
}
useGLTF.preload('/models/soldado_enemigo.glb');
```

## Peso de los archivos (opcional)

Las texturas van en PNG. Para bajar el tamaño 3–5 veces:

```bash
npx @gltf-transform/cli optimize public/models/soldado_enemigo.glb public/models/soldado_enemigo.glb --texture-compress webp
```

Esto también comprime la malla con meshopt; entonces el loader necesita el decodificador:

```js
import { MeshoptDecoder } from 'three/addons/libs/meshopt_decoder.module.js';
loader.setMeshoptDecoder(MeshoptDecoder);
```

## Reemplazar personajes hechos con primitivas

1. Busca en el código `BoxGeometry`, `CapsuleGeometry`, `SphereGeometry`, `CylinderGeometry` y grupos de `Mesh` que formen personajes u objetos.
2. Crea el modelo equivalente con esta skill (mismo tamaño en metros).
3. Sustituye la construcción por la carga del `.glb` y conserva la lógica (posición, colisiones, IA). Si la colisión usaba la geometría, cámbiala por una cápsula o caja **invisible** del mismo tamaño.
4. Borra el código de geometría viejo.
