from unittest import mock

from cterasdk.edge import audit
from cterasdk.edge.enum import AuditEvents713, Mode
from cterasdk.common import Object
from cterasdk.common.utils import Version
from tests.ut.edge import base_edge


class TestEdgeAudit(base_edge.BaseEdgeTest):

    def setUp(self):
        super().setUp()
        self._path = '/shared/audit'

    def test_enable_smb_audit_log_default_params(self):
        self._init_filer()
        audit.Audit(self._filer).enable(self._path)
        self._filer.api.put.assert_called_once_with('/config/logging/files', mock.ANY)
        expected_param = TestEdgeAudit._get_smb_audit_log_settings_param(self._path)
        actual_param = self._filer.api.put.call_args[0][1]
        self._assert_equal_objects(actual_param, expected_param)

    def test_enable_smb_audit_log_default_params_v713(self):
        self._init_filer()
        audit.Audit713(self._filer).enable(self._path)
        self._filer.api.put.assert_called_once_with('/config/logging/files', mock.ANY)
        expected_param = TestEdgeAudit._get_smb_audit_log_settings_param(self._path, [
            'open', 'read', 'write', 'open_denied', 'obj_create', 'obj_delete', 'obj_delete_denied', 'obj_move',
            'get_attribute', 'set_attribute', 'get_extended_attribute', 'set_extended_attribute',
            'delete_extended_attribute', 'get_security', 'set_security', 'set_security_denied', 'change_owner'
        ])
        actual_param = self._filer.api.put.call_args[0][1]
        self._assert_equal_objects(actual_param, expected_param)

    def test_enable_smb_audit_log_custom_events_v713(self):
        self._init_filer()
        audit_events = [AuditEvents713.FileOpen, AuditEvents713.ObjectDelete]
        audit.Audit713(self._filer).enable(self._path, audit_events)
        expected_param = TestEdgeAudit._get_smb_audit_log_settings_param(self._path, audit_events)
        actual_param = self._filer.api.put.call_args[0][1]
        self._assert_equal_objects(actual_param, expected_param)

    def test_audit_module_before_login(self):
        self.assertIs(type(self._filer.audit), audit.Audit)

    def test_audit_module_after_login(self):
        for software_version, expected_class in [
            ('7.8.100', audit.Audit),
            ('7.12', audit.Audit),
            ('7.12.5400', audit.Audit),
            ('7.13', audit.Audit713),
            ('7.13.100.1', audit.Audit713),
            ('8.0', audit.Audit713)
        ]:
            with self.subTest(software_version=software_version):
                self._filer.session().software_version = Version(software_version)
                self._filer._after_login()  # pylint: disable=protected-access
                self.assertIs(type(self._filer.audit), expected_class)

    @staticmethod
    def _get_smb_audit_log_settings_param(
            path,
            audit_events=None,
            log_keep_period=30,
            max_log_kb_size=102400,
            max_rotate_time=1440,
            include_audit_log_tag=True,
            human_readable_audit_log=False):
        settings = Object()
        settings.mode = Mode.Enabled
        settings.path = path
        settings.auditEvents = audit_events or audit.Audit.defaultAuditEvents
        settings.logKeepPeriod = log_keep_period
        settings.maxLogKBSize = max_log_kb_size
        settings.maxRotateTime = max_rotate_time
        settings.includeAuditLogTag = include_audit_log_tag
        settings.humanReadableAuditLog = human_readable_audit_log
        return settings

    def test_disable_smb_audit_log(self):
        self._init_filer()
        audit.Audit(self._filer).disable()
        self._filer.api.put.assert_called_once_with('/config/logging/files/mode', Mode.Disabled)
