# -*- coding: utf-8 -*-
"""Điều phối tác vụ độc lập theo từng Robot ID."""

from concurrent.futures import ThreadPoolExecutor
import threading


class RobotControlManager:
    def __init__(self, max_workers=8):
        self._pool = ThreadPoolExecutor(max_workers=max_workers, thread_name_prefix="RobotControl")
        self._locks = {}
        self._guard = threading.Lock()

    def submit(self, robot_id, function, *args, **kwargs):
        """Robot khác ID chạy song song; tác vụ cùng ID chạy tuần tự."""
        key = str(robot_id)
        with self._guard:
            lock = self._locks.setdefault(key, threading.Lock())

        def run():
            with lock:
                return function(*args, **kwargs)
        return self._pool.submit(run)

    def shutdown(self, wait=False):
        self._pool.shutdown(wait=wait, cancel_futures=False)
