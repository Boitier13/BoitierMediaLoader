"""Assistant externe : installe avec interface, puis restaure si le démarrage échoue."""
import argparse
import ctypes
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import uuid

from app_version import APP_NAME


def log(state, message):
    try:
        state.mkdir(parents=True, exist_ok=True)
        with (state / 'mise-a-jour.log').open('a', encoding='utf-8') as stream:
            stream.write(message + '\n')
    except OSError:
        pass


def wait_for_process(pid):
    from ctypes import wintypes
    kernel = ctypes.WinDLL('kernel32', use_last_error=True)
    kernel.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel.OpenProcess.restype = wintypes.HANDLE
    kernel.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel.CloseHandle.argtypes = [wintypes.HANDLE]
    handle = kernel.OpenProcess(0x00100000, False, pid)
    if not handle:
        if ctypes.get_last_error() == 87:
            return
        # La fermeture complète peut précéder l'ouverture ; refuser en cas de doute.
        raise OSError('Impossible de vérifier la fermeture de l’application')
    try:
        if kernel.WaitForSingleObject(handle, 120000) != 0:
            raise TimeoutError('L’application ne s’est pas fermée')
    finally:
        kernel.CloseHandle(handle)


def file_hash(path):
    h = hashlib.sha256()
    with open(path, 'rb') as stream:
        for part in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(part)
    return h.hexdigest()


def move_retry(source, target):
    for attempt in range(30):
        try:
            os.replace(source, target)
            return
        except PermissionError:
            if attempt == 29:
                raise
            time.sleep(1)


def run_update(args):
    state = Path(args.state).resolve()
    app = Path(args.app).resolve()
    installer = Path(args.installer).resolve()
    exe = app / 'BoitierMediaLoader.exe'
    if (not exe.is_file() or not installer.is_file() or not (app / 'unins000.exe').is_file()
            or state == app or state in app.parents or app in state.parents
            or file_hash(installer) != args.sha256):
        raise ValueError('Installateur ou application invalide')
    wait_for_process(args.pid)
    backup = app.parent / (app.name + '.sauvegarde-' + uuid.uuid4().hex)
    failed = app.parent / (app.name + '.version-non-demarree-' + uuid.uuid4().hex)
    log(state, 'installation : sauvegarde de la version précédente')
    # La sauvegarde reste séparée du dossier des réglages et des téléchargements.
    shutil.copytree(app, backup, symlinks=True)
    installation_started = False
    child = None
    try:
        installation_started = True
        log(state, 'installation : assistant affiché pour validation')
        installer_process = subprocess.run([str(installer), '/CURRENTUSER', f'/DIR={app}', '/BOITIERUPDATE'], check=False)
        log(state, 'assistant terminé : code ' + str(installer_process.returncode))
        if installer_process.returncode != 0:
            raise RuntimeError('Installation annulée ou échouée')
        marker = state / ('demarrage-' + uuid.uuid4().hex + '.ok')
        log(state, 'installation : démarrage de la nouvelle version')
        child = subprocess.Popen([str(exe), '--mise-a-jour-confirmer', str(marker)])
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            if marker.is_file():
                marker.unlink()
                log(state, 'relancé après mise à jour : démarrage confirmé')
                shutil.rmtree(backup, ignore_errors=True)
                return
            if child.poll() is not None:
                break
            time.sleep(0.5)
        if child.poll() is None:
            child.terminate()
            child.wait(timeout=15)
        raise RuntimeError('Le premier démarrage n’a pas été confirmé')
    except Exception:
        if installation_started:
            log(state, 'retour arrière : restauration de la version précédente')
            # On ne supprime jamais la version échouée : elle peut contenir des
            # fichiers externes créés pendant l'installation.
            if app.exists():
                log(state, 'retour arrière : mise à l’écart de la nouvelle version')
                move_retry(app, failed)
            try:
                log(state, 'retour arrière : remise en place de la sauvegarde')
                move_retry(backup, app)
            except Exception:
                if not app.exists() and failed.exists():
                    move_retry(failed, app)
                raise
            subprocess.Popen([str(exe), '--mise-a-jour-restauree'])
            log(state, 'retour arrière : ancienne version relancée')
        raise


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--app', required=True)
    parser.add_argument('--installer', required=True)
    parser.add_argument('--sha256', required=True)
    parser.add_argument('--pid', type=int, required=True)
    parser.add_argument('--state', required=True)
    args = parser.parse_args()
    if sys.platform == 'win32':
        # Évite qu'un exécutable endommagé bloque le retour arrière derrière
        # une boîte système Windows avant même que Popen puisse échouer.
        ctypes.windll.kernel32.SetErrorMode(0x0001 | 0x0002 | 0x8000)
    try:
        run_update(args)
        return 0
    except Exception:
        log(Path(args.state), 'erreur : mise à jour non terminée ; consulter les sauvegardes si nécessaire')
        if sys.platform == 'win32' and os.environ.get('BOITIER_TEST_UPDATER') != '1':
            ctypes.windll.user32.MessageBoxW(0, 'La mise à jour n’a pas pu être terminée. '
                'La version précédente a été conservée ou restaurée lorsque possible. '
                'Consultez le journal de mise à jour.', APP_NAME, 0x30)
        return 1


if __name__ == '__main__':
    sys.exit(main())
