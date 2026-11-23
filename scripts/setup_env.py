"""Prepara el entorno de la skill (solo la primera vez).

Crea scripts/.venv con Python 3.10-3.13 e instala las dependencias. No necesita GPU, navegador ni claves.
Uso:  python setup_env.py
"""
import os
import subprocess
import sys
import venv
from pathlib import Path

HERE = Path(__file__).resolve().parent
VENV = HERE / '.venv'


def venv_python():
    if os.name == 'nt':
        return VENV / 'Scripts' / 'python.exe'
    return VENV / 'bin' / 'python'


def main():
    if not ((3, 10) <= sys.version_info[:2] <= (3, 13)):
        print(f'ERROR: se necesita Python 3.10 a 3.13 (tienes {sys.version.split()[0]}).')
        sys.exit(1)
    if not venv_python().exists():
        print('Creando entorno virtual en scripts/.venv ...')
        venv.EnvBuilder(with_pip=True).create(VENV)
    py = str(venv_python())
    subprocess.check_call([py, '-m', 'pip', 'install', '--upgrade', 'pip', '-q'])
    subprocess.check_call([py, '-m', 'pip', 'install', '-q', '-r', str(HERE / 'requirements.txt')])
    # prueba rápida
    subprocess.check_call([py, '-c', 'import numpy, scipy, skimage, pyfqmr, xatlas, PIL, trimesh; print("ok")'])
    print()
    print('Listo. Usa este Python para los scripts de la skill:')
    print(f'  {py}')


if __name__ == '__main__':
    main()
