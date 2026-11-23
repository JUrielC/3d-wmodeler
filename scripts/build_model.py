"""Construye un modelo 3D (GLB) a partir de una especificación JSON y genera su hoja de revisión.

Uso:
  PY build_model.py --spec ../specs/barril.json --quality draft
  PY build_model.py --spec ../specs/barril.json --quality final --out-dir ../../../../public/models
"""
import argparse
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from sdfmodel.common import WORK_ROOT, BuildError, die, find_repo_root, log  # noqa: E402
from sdfmodel.pipeline import build, load_spec  # noqa: E402


def main():
    ap = argparse.ArgumentParser(description='Modelador 3D por SDF -> GLB')
    ap.add_argument('--spec', required=True, help='ruta al JSON de especificación')
    ap.add_argument('--quality', choices=['draft', 'final'], default='draft')
    ap.add_argument('--out-dir', default=None,
                    help='carpeta destino del .glb (por defecto <repo>/public/models)')
    ap.add_argument('--sandbox', action='store_true', help='escribe el .glb solo en work/<id>/, no en el juego')
    ap.add_argument('--no-preview', action='store_true', help='no generar hoja de revisión')
    args = ap.parse_args()
    try:
        spec = load_spec(args.spec)
        work = WORK_ROOT / spec['id']
        if args.sandbox:
            out = work / f'{spec["id"]}.glb'
        else:
            out_dir = Path(args.out_dir) if args.out_dir else find_repo_root(Path(args.spec).resolve().parent) / 'public' / 'models'
            out = out_dir / f'{spec["id"]}.glb'
        stats = build(spec, args.quality, out, work, preview=not args.no_preview)
    except BuildError as e:
        die(str(e))
    log('listo')
    print(f'GLB: {stats["glb"]}')
    if 'preview' in stats:
        print(f'REVISA ESTA IMAGEN: {stats["preview"]}')
    print(f'Estadísticas: {WORK_ROOT / spec["id"] / "stats.json"}')
    if stats['warnings']:
        print(f'Hay {len(stats["warnings"])} aviso(s); léelos arriba antes de dar el modelo por bueno.')


if __name__ == '__main__':
    main()
