import cterasdk.settings
from ...clients import clients
from ..services import Management
from ..endpoints import EndpointBuilder
from .. import authenticators
from ...common import modules
from ...lib.session.edge import Session


from ...edge import (
    afp, aio, antivirus, array, audit, backup, cache, cli, config, connection, ctera_migrate,
    dedup, directoryservice, drive, files, firmware, ftp, groups, licenses, login,
    logs, mail, network, nfs, ntp, power, quotas, remote, rsync, ransom_protect, services,
    shares, shell, smb, snmp, ssh, ssl, statistics, support, sync, syslog, tasks, telnet,
    timezone, users, volumes,
)


class Clients:

    def __init__(self, edge, core):
        if core:
            edge.session().start_remote_session(core.session())
            self.migrate = clients.RestrictedAPI('migrate')
            self.api = edge.default.clone(clients.API, EndpointBuilder.new(edge.base), authenticator=lambda *_: True)
            self.stats = clients.RestrictedAPI('stats')
            self.io = clients.RestrictedAPI('io')
        else:
            self.migrate = edge.default.clone(clients.Migrate, EndpointBuilder.new(edge.base, '/migration/rest/v1'))
            self.api = edge.default.clone(clients.API, EndpointBuilder.new(edge.base, '/admingui/api'))
            self.stats = edge.default.clone(clients.JSON, EndpointBuilder.new(edge.base, '/stats'))
            self.io = IO(edge)


class IO:

    def __init__(self, edge):
        self._edge = edge
        self._webdav = edge.default.clone(clients.WebDAV, EndpointBuilder.new(edge.base, '/localFiles'))

    @property
    def download(self):
        return self._webdav.download

    @property
    def download_zip(self):
        return self._edge.default.form_data  # pylint: disable=protected-access

    @property
    def upload(self):
        return self._edge.default.form_data  # pylint: disable=protected-access

    @property
    def propfind(self):
        return self._webdav.propfind

    @property
    def mkdir(self):
        return self._webdav.mkcol

    @property
    def copy(self):
        return self._webdav.copy

    @property
    def move(self):
        return self._webdav.move

    @property
    def delete(self):
        return self._webdav.delete


class Edge(Management):  # pylint: disable=too-many-instance-attributes

    def __init__(self, host=None, port=None, https=True, core=None, *, base=None):
        super().__init__(host, port, https, base, cterasdk.settings.edge.syn.settings, core=core)
        self._ctera_session = Session(self.host())
        self._ctera_clients = Clients(self, core)
        self.afp = afp.AFP(self)
        self.aio = aio.AIO(self)
        self.antivirus = antivirus.Antivirus(self)
        self.array = array.Array(self)
        self.audit = modules.initialize(audit.AuditModule, self)
        self.backup = backup.Backup(self)
        self.cache = cache.Cache(self)
        self.cli = cli.CLI(self)
        self.config = config.Config(self)
        self.ctera_migrate = ctera_migrate.CTERAMigrate(self)
        self.dedup = dedup.Dedup(self)
        self.directoryservice = directoryservice.DirectoryService(self)
        self.drive = drive.Drive(self)
        self.files = files.FileBrowser(self)
        self.firmware = firmware.Firmware(self)
        self.ftp = ftp.FTP(self)
        self.groups = groups.Groups(self)
        self.licenses = licenses.Licenses(self)
        self.logs = logs.Logs(self)
        self.mail = mail.Mail(self)
        self.network = modules.initialize(network.NetworkModule, self)
        self.nfs = nfs.NFS(self)
        self.ntp = ntp.NTP(self)
        self.power = power.Power(self)
        self.quotas = quotas.Quotas(self)
        self.ransom_protect = ransom_protect.RansomProtect(self)
        self.rsync = rsync.RSync(self)
        self.services = services.Services(self)
        self.shares = modules.initialize(shares.SharesModule, self)
        self.shell = shell.Shell(self)
        self.smb = smb.SMB(self)
        self.snmp = snmp.SNMP(self)
        self.ssh = ssh.SSH(self)
        self.ssl = modules.initialize(ssl.SSLModule, self)
        self.statistics = statistics.Statistics(self)
        self.support = support.Support(self)
        self.sync = sync.Sync(self)
        self.syslog = syslog.Syslog(self)
        self.tasks = tasks.Tasks(self)
        self.telnet = telnet.Telnet(self)
        self.timezone = timezone.Timezone(self)
        self.users = users.Users(self)
        self.volumes = volumes.Volumes(self)

    def _after_login(self):
        self.audit = modules.initialize(audit.AuditModule, self)
        self.network = modules.initialize(network.NetworkModule, self)
        self.shares = modules.initialize(shares.SharesModule, self)
        self.ssl = modules.initialize(ssl.SSLModule, self)

    @property
    def migrate(self):
        return self.clients.migrate

    @property
    def api(self):
        return self.clients.api

    @property
    def io(self):
        return self.clients.io

    @property
    def _session_id_key(self):
        return '_cteraSessionId_'

    def _authenticator(self, url):
        return authenticators.edge(self.session(), url)

    @property
    def _login_object(self):
        return login.Login(self)

    @property
    def initialized(self):
        return not self._login_object.info().isfirstlogin

    def test(self):
        return connection.test(self)

    def sso(self, ticket, session):
        """
        Single Sign on from CTERA Portal to CTERA Edge Filer.

        :param str ticket: SSO Ticket
        :param dict session: CTERA Portal Session Cookie
        """
        self.default.cookie_jar.update_cookies(session, self.default.baseurl)
        self._login_object.sso(ticket)
        self.session().start_session(self)
        self._after_login()

    def remote_access(self):
        return remote.remote_access(self, self._core)

    @property
    def _omit_fields(self):
        return super()._omit_fields + ['afp', 'aio', 'array', 'audit', 'antivirus', 'backup', 'cache', 'cli', 'config', 'ctera_migrate',
                                       'dedup', 'directoryservice', 'drive', 'files', 'firmware', 'ftp', 'groups', 'licenses', 'logs',
                                       'mail', 'network', 'nfs', 'ntp', 'power', 'ransom_protect', 'rsync', 'services', 'shares', 'shell',
                                       'smb', 'snmp', 'ssh', 'ssl', 'statistics', 'support', 'sync', 'syslog', 'tasks', 'telnet',
                                       'timezone', 'users', 'volumes']
