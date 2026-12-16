import tempfile
import unittest
from django.test import Client
from backend import server


class Api(unittest.TestCase):
    def test_AT17(self):
        with tempfile.TemporaryDirectory() as root:
            server.application(root, 8787)
            client = Client(enforce_csrf_checks=True, HTTP_HOST="127.0.0.1:8787")
            url = "/api/v1/"
            self.assertEqual(client.get(url + "status").status_code, 403)
            data = {"token": server.local.token}
            self.assertEqual(client.post(url + "login", data).status_code, 403)
            headers = dict(
                HTTP_X_CSRFTOKEN=client.get(url + "session").json()["csrf"],
                HTTP_ORIGIN="http://127.0.0.1:8787",
            )
            response = client.post(url + "login", data, **headers)
            self.assertEqual(response.status_code, 200)
            headers.update(
                HTTP_X_CSRFTOKEN=response.json()["csrf"], HTTP_IDEMPOTENCY_KEY="1" * 32
            )
            self.assertEqual(
                client.post(url + "login", data, **headers).status_code, 403
            )
            self.assertEqual(
                client.post(
                    url + "setup", {"params": '{"role":"internal"}'}, **headers
                ).status_code,
                403,
            )
            self.assertEqual(
                client.post(
                    url + "receive", {"params": '{"path":"unregistered"}'}, **headers
                ).status_code,
                400,
            )
            self.assertEqual(client.get(url + "status").json(), {})
            self.assertEqual(client.post(url + "task", {}).status_code, 403)
            for _ in range(2):
                self.assertEqual(
                    client.post(url + "task", {}, **headers).status_code, 202
                )
            self.assertEqual(
                client.post(url + "review", {}, **headers).status_code, 409
            )
            server.local.jobs.pool.shutdown()
