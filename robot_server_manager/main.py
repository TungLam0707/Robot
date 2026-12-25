# -*- coding: utf-8 -*-
"""Điểm khởi chạy Robot Server Manager."""

import os
import sys

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

from gui.robot_server_manager_support import main

if __name__ == "__main__":
    main()
