"""Règles de sécurité partagées par la file d'attente."""
import os


def has_active_duplicate(jobs, url, folder):
    """Un même lien ne doit pas écrire deux fois dans un dossier en parallèle."""
    target = os.path.normcase(os.path.abspath(folder))
    return any(job.kind in ('wait', 'run') and job.url == url
               and os.path.normcase(os.path.abspath(job.opts['folder'])) == target
               for job in jobs)


# Empêche deux liens ou playlists désignant le même média d'écrire ensemble.
# Cette protection est limitée à une instance de l'application.
from contextlib import contextmanager
import threading


class LockWaitCancelled(Exception):
    """La tâche a été annulée avant d'obtenir le verrou du média."""


class MediaLocks:
    def __init__(self):
        self._guard = threading.Lock()
        self._entries = {}

    @contextmanager
    def acquire(self, key, cancelled=None):
        with self._guard:
            entry = self._entries.get(key)
            if entry is None:
                entry = [threading.Lock(), 0]
                self._entries[key] = entry
            entry[1] += 1
        acquired = False
        try:
            while not acquired:
                if cancelled and cancelled():
                    raise LockWaitCancelled('Attente du média annulée')
                acquired = entry[0].acquire(timeout=0.1)
            if cancelled and cancelled():
                raise LockWaitCancelled('Attente du média annulée')
            yield
        finally:
            if acquired:
                entry[0].release()
            with self._guard:
                entry[1] -= 1
                if not entry[1]:
                    del self._entries[key]
