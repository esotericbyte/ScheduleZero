"""Serve the DingDongHandler over ZeroMQ, as a ScheduleZero remote handler.

This is the old ``tests/ding_dong_handler.py`` process shape: the handler binds
a REP socket, registers with a ScheduleZero server and answers its job calls.
It needs the scheduler package, which the test bed installs as the optional
``schedulezero`` dependency group.
"""
from __future__ import annotations

from typing import Any

from schedule_zero.zmq_handler_base import ZMQHandlerBase

from .ding_dong import DingDongHandler, Params

# The two modes of the old handler, so both can run side by side.
TEST_MODE = {"handler_id": "ding-dong-test", "handler_port": 4246, "server_port": 4242}
DEPLOY_MODE = {"handler_id": "ding-dong-handler", "handler_port": 4245, "server_port": 4243}


class DingDongZMQHandler(ZMQHandlerBase):
    """Exposes a DingDongHandler's four methods to a ScheduleZero server."""

    def __init__(
        self,
        chimes: DingDongHandler,
        *,
        handler_id: str,
        handler_address: str,
        server_address: str,
        registration_retry_interval: int = 15,
        max_registration_retries: int = 5,
    ) -> None:
        # ZMQHandlerBase collects the public methods during __init__, so the
        # delegate has to be in place first.
        self._chimes = chimes
        super().__init__(
            handler_id=handler_id,
            handler_address=handler_address,
            server_address=server_address,
            registration_retry_interval=registration_retry_interval,
            max_registration_retries=max_registration_retries,
        )

    def play_hour_bongs(self, params: Params = None) -> dict[str, Any]:
        return self._chimes.play_hour_bongs(params)

    def play_quarter_chime(self, params: Params = None) -> dict[str, Any]:
        return self._chimes.play_quarter_chime(params)

    def get_chime_log(self, params: Params = None) -> dict[str, Any]:
        return self._chimes.get_chime_log(params)

    def clear_log(self, params: Params = None) -> dict[str, Any]:
        return self._chimes.clear_log(params)
