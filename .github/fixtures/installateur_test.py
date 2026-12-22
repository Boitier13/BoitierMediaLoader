"""Adaptateur CI : exécute le vrai installateur sans interaction dans le runner.

Cet exécutable de test n'est jamais inclus dans l'application distribuée.
"""
import os
import subprocess
import sys

if __name__ == '__main__':
    destination = next(arg for arg in sys.argv[1:] if arg.startswith('/DIR='))
    result = subprocess.run([os.environ['BOITIER_FIXTURE_INSTALLER'], '/VERYSILENT',
                             '/SUPPRESSMSGBOXES', '/NORESTART', '/CURRENTUSER', destination])
    sys.exit(result.returncode)
