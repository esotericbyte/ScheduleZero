"""The handler the dispatch tests call: methods that take a known time.

``tests/test_async_dispatch.py`` runs it in the test's own process, and
starts it as a process of its own for the test that goes through a real
server::

    python tests/async_dispatch_handler.py HANDLER_ID HANDLER_ADDRESS SERVER_ADDRESS MAX_WORKERS
"""
import signal
import sys
import threading
import time

from schedule_zero.zmq_handler_base import ZMQHandlerBase


class TimedHandler(ZMQHandlerBase):
    """Synchronous job methods, and a record of every call made to them."""

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self._calls_lock = threading.Lock()
        # (method, params, start, end, thread name), with times from time.monotonic().
        self.calls = []

    def _note(self, method, params, started):
        with self._calls_lock:
            self.calls.append(
                (method, params, started, time.monotonic(), threading.current_thread().name)
            )

    def work(self, params):
        """Block for ``params["seconds"]``, as a synchronous job does."""
        started = time.monotonic()
        time.sleep(float(params.get("seconds", 0)))
        self._note("work", params, started)
        return {"worked": params.get("seconds", 0), "tag": params.get("tag")}

    def echo(self, params):
        started = time.monotonic()
        self._note("echo", params, started)
        return {"echo": params}

    def fail(self, params):
        started = time.monotonic()
        self._note("fail", params, started)
        raise RuntimeError("the job went wrong")

    def _calls_of(self, method):
        with self._calls_lock:
            return [call for call in self.calls if call[0] == method]


def main(argv):
    handler_id, handler_address, server_address, max_workers = argv
    handler = TimedHandler(
        handler_id=handler_id,
        handler_address=handler_address,
        server_address=server_address,
        registration_retry_interval=1,
        max_registration_retries=30,
        max_workers=int(max_workers),
    )
    for sig in (signal.SIGINT, signal.SIGTERM):
        signal.signal(sig, lambda *_: handler.stop())
    handler.run()


if __name__ == "__main__":
    main(sys.argv[1:])
