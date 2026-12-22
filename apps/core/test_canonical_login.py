from django.http import HttpResponse
from django.test import RequestFactory, SimpleTestCase, override_settings

from config.canonical_login import CanonicalLoginMiddleware


@override_settings(ALLOWED_HOSTS=['test.run.app', 'jogivibes.com'])
class CanonicalLoginMiddlewareTests(SimpleTestCase):
    def setUp(self):
        self.factory = RequestFactory()
        self.middleware = CanonicalLoginMiddleware(lambda request: HttpResponse('passed'))

    def test_direct_cloud_run_login_redirects_and_preserves_query(self):
        request = self.factory.get('/accounts/login/?next=/dashboard/', HTTP_HOST='test.run.app')
        response = self.middleware(request)
        self.assertEqual(response.status_code, 302)
        self.assertEqual(response['Location'], 'https://jogivibes.com/accounts/login/?next=/dashboard/')

    def test_cloudflare_and_other_requests_pass_through(self):
        for path, method, headers in [
            ('/accounts/login/', 'get', {'HTTP_CF_RAY': 'test'}),
            ('/accounts/login/', 'get', {'HTTP_CF_WORKER': 'example'}),
            ('/accounts/login/', 'post', {}),
            ('/trips/', 'get', {}),
        ]:
            with self.subTest(path=path, method=method, headers=headers):
                request = getattr(self.factory, method)(path, HTTP_HOST='test.run.app', **headers)
                self.assertEqual(self.middleware(request).content, b'passed')
