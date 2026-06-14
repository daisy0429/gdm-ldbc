# -*- coding: utf-8 -*-
"""setting.py — Global configuration center for gdm-bench."""

import pathlib
import os
from datetime import datetime

from dotenv import load_dotenv

load_dotenv()

WORKSPACE_PATH = pathlib.Path(__file__).parent.parent

DATA_FOLDER = os.environ.get("DATA_FOLDER") or "data/ldbc-sf1"
GDM_HOST = os.environ.get("GDM_HOST") or "10.86.11.245"
GDM_PORT_BOLT = int(os.environ.get("GDM_PORT_BOLT") or "7690")
GDM_PORT_HTTP = int(os.environ.get("GDM_PORT_HTTP") or "9095")
GDM_PORT_ADMIN = int(os.environ.get("GDM_PORT_ADMIN") or "9800")
GDM_PORT_GRPC = int(os.environ.get("GDM_PORT_GRPC") or "9830")
GDM_USER = os.environ.get("GDM_USER") or "neo4j"
GDM_PASSWORD = os.environ.get("GDM_PASSWORD") or "password"
GDM_SPACE = os.environ.get("GDM_SPACE") or "default"
GDM_GRAPH = os.environ.get("GDM_GRAPH") or "ldbc_snb"
GDM_ADMIN_BIN = os.environ.get("GDM_ADMIN_BIN") or "gdm-admin"
K6_BIN = os.environ.get("K6_BIN") or "scripts/k6"
DATA_DIR = os.environ.get("DATA_DIR") or "data"
LDBC_PARAM_FOLDER = os.environ.get("LDBC_PARAM_FOLDER") or ""

DINGDING_SECRET = os.environ.get("DINGDING_SECRET")
DINGDING_WEBHOOK = os.environ.get("DINGDING_WEBHOOK")

SQLALCHEMY_URI = os.environ.get("SQLALCHEMY_URI") or "sqlite:///./gdm-bench.db"
INFLUXDB_URL = os.environ.get("INFLUXDB_URL", None)
