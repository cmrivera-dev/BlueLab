# SPDX-FileCopyrightText: 2025-2026 Carlos RIVERA <https://cmrivera.dev/>
# SPDX-License-Identifier: GPL-3.0-only

from base.external_control import ExternalControl
from base.server_config import ServerConfiguration


def test_external_control_binds_address_from_server_toml(tmp_path, monkeypatch):
    class FakeSocket:
        def __init__(self):
            self.bound_address = None

        def setsockopt(self, *_arguments):
            pass

        def bind(self, address):
            self.bound_address = address

        def close(self, **_arguments):
            pass

    class FakeContext:
        def __init__(self):
            self.socket_instance = FakeSocket()

        def socket(self, _socket_type):
            return self.socket_instance

        def term(self):
            pass

    context = FakeContext()
    monkeypatch.setattr("base.external_control.zmq.Context", lambda: context)
    config_path = tmp_path / "server.toml"
    config_path.write_text(
        '[server]\nexternal_control_address = "tcp://127.0.0.1:8087"\n',
        encoding="utf-8",
    )
    configuration = ServerConfiguration(config_path)

    control = ExternalControl(
        [],
        address=configuration.external_control_address,
    )

    assert (
        context.socket_instance.bound_address
        == configuration.external_control_address
    )
    control.close()
