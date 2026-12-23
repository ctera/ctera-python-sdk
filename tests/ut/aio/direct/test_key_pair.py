import asyncio
from unittest import mock
import munch
import cterasdk.settings
from cterasdk import exceptions
from cterasdk.clients.tracers.requests import redact
from cterasdk.direct.types import CompressionLib
from . import base


class TestDirectKeyPair(base.BaseAsyncDirect):

    def setUp(self):  # pylint: disable=arguments-differ
        self._set_credentials('access', 'secret')
        self._file_id = 12345
        self._metadata = munch.Munch(
            chunks=[munch.Munch(url='https://storage/block', len=1)],
            encrypt_info=munch.Munch(data_encrypted=False),
            compression_type=CompressionLib.Off
        )

    async def test_secret_key_is_not_sent_when_access_key_is_accepted(self):
        await self._get_metadata(accepted='Bearer access')
        self.assertEqual(['Bearer access'], self._sent())

    async def test_key_pair_is_sent_after_one_refusal_and_remembered(self):
        for error in (exceptions.transport.Unauthorized, exceptions.transport.InternalServerError):
            with self.subTest(error=error.__name__):
                self._set_credentials('access', 'secret')
                await self._get_metadata(accepted='Bearer access:secret', error=error)
                await self._get_metadata(accepted='Bearer access:secret', error=error)
                self.assertEqual(['Bearer access', 'Bearer access:secret', 'Bearer access:secret'], self._sent())

    async def test_concurrent_requests_all_fall_back_to_key_pair(self):
        both_refused = asyncio.Barrier(2)

        async def get(_, headers):
            if headers['Authorization'] != 'Bearer access:secret':
                await both_refused.wait()
                raise self._error(exceptions.transport.Unauthorized)
            return self._metadata

        self._direct._api.get.side_effect = get  # pylint: disable=protected-access
        await asyncio.wait_for(asyncio.gather(self._direct.metadata(1), self._direct.metadata(2)), 5)
        self.assertEqual(4, len(self._sent()))

    async def test_secret_key_is_not_sent_on_portal_error_after_access_key_was_accepted(self):
        await self._get_metadata(accepted='Bearer access')
        with self.assertRaises(exceptions.direct.InvalidRequest):
            await self._get_metadata(accepted=None, error=exceptions.transport.InternalServerError)
        self.assertEqual({'Bearer access'}, set(self._sent()))

    async def test_key_pair_is_sent_when_unauthorized_after_access_key_was_accepted(self):
        await self._get_metadata(accepted='Bearer access')
        await self._get_metadata(accepted='Bearer access:secret')
        self.assertEqual(['Bearer access', 'Bearer access', 'Bearer access:secret'], self._sent())

    async def test_wrong_secret_key_is_refused(self):
        with self.assertRaises(exceptions.direct.AuthorizationError):
            await self._get_metadata(accepted='Bearer access:other')

    async def test_service_token_is_always_sent_alone(self):
        for token in ('header.payload.signature', '8e2f1c3a-0b7d-4a55-9c1e-2f6d7a8b9c0d'):
            with self.subTest(token=token):
                self._set_credentials(token, 'encryption-key')
                with self.assertRaises(exceptions.direct.AuthorizationError):
                    await self._get_metadata(accepted=None)
                self.assertEqual({f'Bearer {token}'}, set(self._sent()))

    async def test_secret_key_is_not_sent_over_http(self):
        for error in (exceptions.transport.Unauthorized, exceptions.transport.InternalServerError):
            with self.subTest(error=error.__name__):
                self._set_credentials('access', 'secret', 'http://portal.example.com')
                with self.assertRaises(exceptions.direct.InsecureConnectionError):
                    await self._get_metadata(accepted='Bearer access:secret', error=error)
                self.assertEqual({'Bearer access'}, set(self._sent()))

    async def test_access_key_is_accepted_over_http(self):
        self._set_credentials('access', 'secret', 'http://portal.example.com')
        await self._get_metadata(accepted='Bearer access')
        self.assertEqual(['Bearer access'], self._sent())

    async def test_key_pair_is_sent_over_https_or_to_this_machine(self):
        for baseurl in ('https://portal.example.com', 'http://localhost:8080', 'http://127.0.0.1', 'http://[::1]:8080'):
            with self.subTest(baseurl=baseurl):
                self._set_credentials('access', 'secret', baseurl)
                await self._get_metadata(accepted='Bearer access:secret')
                self.assertEqual(['Bearer access', 'Bearer access:secret'], self._sent())

    async def test_key_pair_is_sent_over_http_when_allowed(self):
        self._set_credentials('access', 'secret', 'http://portal.example.com')
        with mock.patch.object(cterasdk.settings.io.direct, 'allow_http', True):
            await self._get_metadata(accepted='Bearer access:secret')
        self.assertEqual(['Bearer access', 'Bearer access:secret'], self._sent())

    async def test_service_token_refused_over_http_is_a_regular_authorization_error(self):
        self._set_credentials('header.payload.signature', 'encryption-key', 'http://portal.example.com')
        with self.assertRaises(exceptions.direct.AuthorizationError) as error:
            await self._get_metadata(accepted=None)
        self.assertNotIsInstance(error.exception, exceptions.direct.InsecureConnectionError)
        self.assertEqual({'Bearer header.payload.signature'}, set(self._sent()))

    def test_authorization_header_is_redacted_from_debug_log(self):
        self.assertNotIn('secret', str(redact({'Authorization': 'Bearer access:secret', 'Accept': '*/*'})))

    def _set_credentials(self, access, secret, baseurl=''):
        super().setUp(access, secret, baseurl)

    async def _get_metadata(self, accepted, error=exceptions.transport.Unauthorized):
        def get(_, headers):
            if headers['Authorization'] != accepted:
                raise self._error(error)
            return self._metadata
        self._direct._api.get.side_effect = get  # pylint: disable=protected-access
        with mock.patch('asyncio.sleep'):
            return await self._direct.metadata(self._file_id)

    def _sent(self):
        calls = self._direct._api.get.call_args_list  # pylint: disable=protected-access
        return [call.kwargs['headers']['Authorization'] for call in calls]

    @staticmethod
    def _error(error):
        return error(munch.Munch(request=munch.Munch(url='/xyz')))
