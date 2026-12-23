import unittest
from media_log import TRUNCATED, append_bounded_log, redact_log


class LogTests(unittest.TestCase):
    def test_urls_and_common_secrets_are_redacted(self):
        message = ('Échec https://user:pass@example.test/private/token?secret=abc#frag '
                   'token=private cookie=abc\nAuthorization: Bearer XYZSECRET\nCookie: SID=SESSION; uid=123')
        result = redact_log(message)
        for secret in ('user', 'pass', 'example.test', 'secret=abc', 'XYZSECRET', 'SESSION', 'uid=123', 'private', 'cookie=abc'):
            self.assertNotIn(secret, result)
        self.assertIn('[lien masqué]', result)
        self.assertIn('token=[masqué]', result)

    def test_cap_preserves_latest_messages_and_marker(self):
        result = append_bounded_log('ancien\n' * 30, 'dernier\n', 100)
        self.assertLessEqual(len(result), 100)
        self.assertTrue(result.startswith(TRUNCATED))
        self.assertTrue(result.endswith('dernier\n'))
        self.assertEqual(append_bounded_log('un\n', 'deux\n', 100), 'un\ndeux\n')
        self.assertLessEqual(len(append_bounded_log('', 'x' * 500, 25)), 25)


if __name__ == '__main__':
    unittest.main()
