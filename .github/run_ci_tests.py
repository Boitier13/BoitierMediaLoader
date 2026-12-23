"""Exécute unittest et rend les échecs lisibles dans les annotations GitHub."""
import os
import sys
import unittest
from pathlib import Path

# L'exécution d'un script dans .github ne met pas le dépôt dans sys.path.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))


def escape(value):
    return str(value).replace('%', '%25').replace('\r', '%0D').replace('\n', '%0A')


class CIResult(unittest.TextTestResult):
    def _annotate(self, test, err):
        if os.environ.get('GITHUB_ACTIONS') == 'true':
            detail = self._exc_info_to_string(err, test)[-2500:]
            print(f'::error title={escape(test.id())}::{escape(detail)}', flush=True)

    def addFailure(self, test, err):
        super().addFailure(test, err)
        self._annotate(test, err)

    def addError(self, test, err):
        super().addError(test, err)
        self._annotate(test, err)

    def addSubTest(self, test, subtest, err):
        super().addSubTest(test, subtest, err)
        if err is not None:
            self._annotate(subtest, err)


if __name__ == '__main__':
    suite = unittest.defaultTestLoader.discover('tests')
    result = unittest.TextTestRunner(verbosity=2, resultclass=CIResult).run(suite)
    sys.exit(not result.wasSuccessful())
