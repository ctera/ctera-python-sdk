from unittest import mock
from cterasdk import ctera_direct
from .. import base


class BaseAsyncDirect(base.BaseAsyncTest):

    def setUp(self, access=None, secret=None, baseurl=''):
        super().setUp()
        self._direct = ctera_direct.client.DirectIO(baseurl, access, secret)
        self._direct._api.get = mock.AsyncMock()  # pylint: disable=protected-access
        self._direct._client.get = mock.AsyncMock()  # pylint: disable=protected-access
        self._authorization_header = {'Authorization': f'Bearer {access}'}
