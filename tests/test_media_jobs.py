from types import SimpleNamespace
import unittest
import threading
from media_jobs import LockWaitCancelled, MediaLocks, has_active_duplicate


def job(kind='wait', url='https://example.test/a', folder='downloads'):
    return SimpleNamespace(kind=kind, url=url, opts={'folder': folder})


class JobRulesTests(unittest.TestCase):
    def test_duplicate_active_job_same_folder(self):
        for kind in ('wait', 'run'):
            self.assertTrue(has_active_duplicate([job(kind)], 'https://example.test/a', './downloads'))

    def test_finished_or_different_jobs_are_not_duplicates(self):
        for kind in ('ok', 'err', 'cancel'):
            self.assertFalse(has_active_duplicate([job(kind)], 'https://example.test/a', 'downloads'))
        self.assertFalse(has_active_duplicate([job()], 'https://example.test/b', 'downloads'))
        self.assertFalse(has_active_duplicate([job()], 'https://example.test/a', 'elsewhere'))


class MediaLocksTests(unittest.TestCase):
    def test_same_media_waits_different_media_proceeds_and_cancel_is_respected(self):
        locks = MediaLocks()
        started = threading.Event()
        entered = threading.Event()
        cancelled = threading.Event()
        errors = []

        def waiter():
            started.set()
            try:
                with locks.acquire(('folder', 'youtube', 'one'), cancelled.is_set):
                    entered.set()
            except LockWaitCancelled:
                errors.append('cancelled')

        with locks.acquire(('folder', 'youtube', 'one')):
            thread = threading.Thread(target=waiter)
            thread.start()
            self.assertTrue(started.wait(2))
            with locks.acquire(('folder', 'youtube', 'two')):
                self.assertFalse(entered.is_set())
            cancelled.set()
            thread.join(2)
            self.assertFalse(thread.is_alive())
        self.assertEqual(errors, ['cancelled'])
        self.assertFalse(entered.is_set())
        with locks.acquire(('folder', 'youtube', 'one')):
            pass
        self.assertEqual(locks._entries, {})


if __name__ == '__main__':
    unittest.main()
