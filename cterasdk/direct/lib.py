import logging
import asyncio
import cterasdk.settings

from ..lib.retries import execute_with_retries
from ..objects import uri
from .types import Metadata, Block
from .crypto import decrypt_key, decrypt_block
from .decompressor import decompress
from ..exceptions.transport import BadRequest, Unauthorized, Unprocessable, InternalServerError, HTTPError
from ..exceptions.direct import (
    AuthorizationError, BlockListConnectionError, BlockListTimeout, BlockValidationException, BlocksNotFoundError,
    DecompressBlockError, DecryptBlockError, DecryptKeyError, DirectIOError, DownloadConnectionError,
    DownloadError, DownloadTimeout, InsecureConnectionError, InvalidRequest, ObjectNotFoundError, UnsupportedStorageError
)


logger = logging.getLogger('cterasdk.direct')


@execute_with_retries(retries=3, backoff=1, max_backoff=10)
async def get_object(client, file_id, chunk):
    """
    Get Object from a Signed URL.

    :param int file_id: File ID.
    :param cterasdk.direct.types.Chunk chunk: Chunk.
    :returns: Object
    :rtype: bytes
    """
    message = (
        f"Downloading block #{chunk.number} "
        f"(offset={chunk.offset}, length={chunk.length})"
    )

    if file_id:
        message += f" for file ID {file_id}"

    error_message, exception = None, None

    logger.debug(message)
    try:
        response = await client.get(chunk.url)
        return await response.read()
    except ConnectionError:
        error_message = 'connection'
        exception = DownloadConnectionError(file_id, chunk)
    except asyncio.TimeoutError:
        error_message = 'timeout'
        exception = DownloadTimeout(file_id, chunk)
    except IOError as error:
        error_message = 'io'
        exception = DownloadError(error, file_id, chunk)
    except HTTPError as error:
        error_message = 'unknown'
        exception = DownloadError(error.error, file_id, chunk)

    error_messages = {
        "connection": "Connection error",
        "timeout": "Timed out",
        "io": "I/O error",
        "unknown": "Unknown error"
    }

    message = (
        f"Failed to download block #{chunk.number} "
        f"(offset={chunk.offset}, length={chunk.length})"
    )
    if file_id:
        message = message + f" for file ID {file_id}"

    message = message + f": {error_messages.get(error_message, 'Unknown error')}."
    logger.error(message)
    raise exception


async def decrypt_object(file_id, encrypted_object, encryption_key, chunk):
    """
    Decrypt Encrypted Object.

    :param bytes encrypted_object: Encrypted object.
    :param bytes encryption_key: Encryption key.
    :param cterasdk.direct.types.Chunk chunk: Chunk.
    :returns: Decrypted Object.
    :rtype: bytes
    """
    try:
        return decrypt_block(encrypted_object, encryption_key) if encryption_key is not None else encrypted_object
    except DirectIOError:
        logger.error('Failed to decrypt block.')
        raise DecryptBlockError(file_id, chunk)


async def decompress_object(file_id, compressed_object, compression_library, chunk):
    """
    Decompress Object.

    :param bytes compressed_object: Compressed object.
    :param str compression_library: Compression library.
    :param cterasdk.direct.types.Chunk chunk: Chunk.
    :returns: Decompressed Object.
    :rtype: bytes
    """
    try:
        decompressed_object = decompress(compressed_object) if compression_library is not None else compressed_object
        if chunk.length != len(decompressed_object):
            logger.error('Expected block length does not match decrypted and decompressed block length.')
            raise BlockValidationException(file_id, chunk)
        return decompressed_object
    except DirectIOError as e:
        logger.error('Failed to decompress block.')
        raise DecompressBlockError(file_id, chunk) from e


async def process_chunk(client, file_id, chunk, encryption_key, compression_library, semaphore):
    """
    Process a Chunk.

    :param cterasdk.clients.clients.AsyncClient client: Asynchronous HTTP Client.
    :param int file_id: File ID.
    :param cterasdk.direct.types.Chunk chunk: Chunk.
    :param str encryption_key: Encryption key.
    :param str compression_library: Compression library.
    :param asyncio.Semaphore semaphore: Semaphore.
    :param bool,optional encrypted: Decrypt the downloaded object. Defaults to ``True``.
    :param bool,optional compressed: Decompress the downloaded object. Defaults to ``True``.

    :returns: Block
    :rtype: cterasdk.direct.types.Block
    """
    async def process(client, chunk, encryption_key):
        message = (
            f"Processing block #{chunk.number} "
            f"(offset={chunk.offset}, length={chunk.length})"
        )
        if file_id:
            message = message + f" for file ID {file_id}"
        logger.debug(message)
        encrypted_object = await get_object(client, file_id, chunk)
        decrypted_object = await decrypt_object(file_id, encrypted_object, encryption_key, chunk)
        decompressed_object = await decompress_object(file_id, decrypted_object, compression_library, chunk)
        return Block(file_id, chunk.number, chunk.offset, decompressed_object, chunk.length)

    if semaphore is not None:
        async with semaphore:
            return await process(client, chunk, encryption_key)
    return await process(client, chunk, encryption_key)


async def process_chunks(client, file_id, chunks, encryption_key, compression_library, semaphore=None):
    """
    Process Chunks Asynchronously.

    :param cterasdk.clients.clients.AsyncClient client: Asynchronous HTTP Client.
    :param int file_id: File ID.
    :param list[cterasdk.direct.types.Chunk] chunks: Chunk.
    :param str encryption_key: Encryption key.
    :param str compression_library: Compression library.
    :param asyncio.Semaphore,optional semaphore: Semaphore.
    :returns: List of futures.
    :rtype: list[asyncio.Task]
    """
    message = [f"Processing {len(chunks)} blocks"]
    if file_id:
        message.append(f"for file ID {file_id}")
    if semaphore:
        message.append(f"using up to {semaphore._value} workers")  # pylint: disable=protected-access
    logger.debug(' '.join(message))
    futures = []
    for chunk in chunks:
        futures.append(asyncio.create_task(process_chunk(
            client, file_id, chunk, encryption_key, compression_library, semaphore)))
    return futures


def decrypt_encryption_key(file_id, wrapped_key, secret_access_key):
    """
    Decrypt Encryption Key.

    :param int file_id: File ID.
    :param str wrapped_key: Encryption Key.
    :param str secret_access_key: Secret Access Key.
    :returns: Decrypted Encryption Key.
    :rtype: bytes
    """
    try:
        return decrypt_key(wrapped_key, secret_access_key)
    except DirectIOError:
        logger.error('Failed to decrypt secret key.')
        raise DecryptKeyError(file_id)


def secret_key_allowed(baseurl):
    """
    The secret key is not sent over HTTP, unless the Portal runs on this machine or HTTP was explicitly allowed.
    """
    url = uri.components(baseurl)
    return url.scheme != 'http' or url.hostname in ('localhost', '127.0.0.1', '::1') or cterasdk.settings.io.direct.allow_http


async def authorized_get(api, credentials, file_id):
    """
    List blocks using the access key. If refused, use the access key and the secret key.

    The expected credentials depend on the Portal version. A refusal is either 401 or 500.
    Once the access key alone was accepted, 500 is a Portal error and the secret key is not sent.
    """
    bearer = credentials.bearer
    bearer_with_secret = credentials.bearer_with_secret
    try:
        response = await api.get(f'{file_id}', headers={'Authorization': bearer})
        if bearer != bearer_with_secret:
            credentials.access_key_accepted = True
        return response
    except (Unauthorized, InternalServerError) as error:
        if bearer_with_secret is None or bearer_with_secret == bearer:
            raise
        if credentials.access_key_accepted and isinstance(error, InternalServerError):
            raise
        if not secret_key_allowed(api.baseurl):
            raise InsecureConnectionError(file_id) from error
        response = await api.get(f'{file_id}', headers={'Authorization': bearer_with_secret})
        credentials.send_secret_key = True
        return response


@execute_with_retries(retries=3, backoff=1, max_backoff=10)
async def get_chunks(api, credentials, file_id):
    """
    Get Chunks.

    :param cterasdk.clients.clients.AsyncJSON api: Asynchronous JSON Client.
    :param cterasdk.direct.credentials.BaseCredentials credentials: Credentials.
    :param int file_id: File ID.
    :returns: Wrapped key and file chunks.
    :rtype: cterasdk.direct.types.Metadata
    """
    logger.debug('Listing blocks for file ID: %s', file_id)
    try:
        response = await authorized_get(api, credentials, file_id)
        if not response.chunks:
            logger.error('Could not find blocks for file ID: %s.', file_id)
            raise BlocksNotFoundError(file_id)
        return Metadata(file_id, response)
    except BadRequest as error:
        raise ObjectNotFoundError(file_id) from error
    except Unauthorized as error:
        raise AuthorizationError(file_id) from error
    except Unprocessable as error:
        raise UnsupportedStorageError(file_id) from error
    except InternalServerError as error:
        raise InvalidRequest(file_id) from error
    except ConnectionError:
        logger.error('Failed to list blocks for file ID: %s due to a connection error.', file_id)
        raise BlockListConnectionError(file_id)
    except asyncio.TimeoutError:
        logger.error('Timed out while listing blocks for file ID: %s.', file_id)
        raise BlockListTimeout(file_id)
