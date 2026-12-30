# Copyright (c) 2025-2026 Qualcomm Technologies, Inc. and/or its subsidiaries.
# SPDX-License-Identifier: BSD-3-Clause

import logging
import threading
from concurrent.futures import ThreadPoolExecutor

from flask import Flask
from flask_restx import Api as RestxApi
from flask_restx import Resource, reqparse
from werkzeug.exceptions import BadRequest, InternalServerError, NotFound
from werkzeug.serving import run_simple

from .debugboard import Board


class Api(RestxApi):
    """flask-restx Api without the Swagger UI or its root route

    flask-restx normally registers its own endpoint at "/" which would conflict with BoardList
    This keeps "/" free, as in Flask-RESTful
    """

    def _register_doc(self, app_or_blueprint):
        pass


app = Flask(__name__)
# Without the root endpoint flask-restx cannot render /swagger.json (it would
# answer 500), so leave the spec out too. add_specs has to go to init_app():
# the constructor does not pass it on.
api = Api(doc=False)
api.init_app(app, add_specs=False)

logger = logging.getLogger()
boards = {}
# One single-worker executor per board: requests for the same board are
# executed one at a time in FIFO order, different boards run in parallel.
executors = {}
tac_config = None
open_lock = threading.Lock()

rparser = reqparse.RequestParser()
rparser.add_argument(
    "value", type=int, help="1 for setting pin HIGH, 0 for setting pin LOW"
)


def find_board(boardid):
    # A board that was missing when the service started (unplugged, or its
    # hub not up yet) is looked for again on each request until it appears.
    b = boards.get(boardid)
    if b is None and boardid in boards:
        with open_lock:
            b = boards.get(boardid)
            if b is None:
                try:
                    b = Board.create_board(boardid, tac_config)
                except Exception as e:
                    logger.error(f"Opening board {boardid} failed: {e}")
                if b is not None:
                    logger.info(f"Board {boardid} found")
                    boards[boardid] = b
    return b


def get_board(boardid):
    b = find_board(boardid)
    if b is None:
        raise NotFound(f"unknown board {boardid}")
    return b


def run_on_board(boardid, fn):
    b = get_board(boardid)
    return executors[boardid].submit(fn, b).result()


def raise_failure(boardid, name, error):
    # Answer with what went wrong rather than a bare 500, so a client can
    # report why the board did not respond. flask-restful logs the traceback.
    raise InternalServerError(f"{boardid}: {name} failed: {error}") from error


def snapshot_pins(b):
    # Copy while still on the board worker so the response isn't mutated by
    # the next queued request during serialization.
    return {k: dict(v) for k, v in b.pins.items()}


class BoardView(Resource):
    def get(self, boardid):
        return find_board(boardid) or {}


class BoardList(Resource):
    def get(self):
        return boards


class QuickMethodView(Resource):
    def get(self, boardid, name):
        b = find_board(boardid)
        if b:
            return b.quick_methods.get(name, {})
        return {}

    def put(self, boardid, name):
        # name comes from the URL: only dispatch to registered quick methods,
        # never to arbitrary Board attributes.
        if name not in get_board(boardid).quick_methods:
            raise NotFound(f"unknown quick method {name}")

        def job(b):
            try:
                getattr(b, name)()
            except Exception as e:
                raise_failure(boardid, name, e)
            return snapshot_pins(b)

        return run_on_board(boardid, job)


class QuickMethodList(Resource):
    def get(self, boardid):
        b = find_board(boardid)
        if b:
            return b.quick_methods
        return {}


class CommandView(Resource):
    def get(self, boardid, name):
        b = find_board(boardid)
        if b:
            return b.commands.get(name, {})
        return {}

    def put(self, boardid, name):
        args = rparser.parse_args()
        value = args.get("value")
        if value is None:
            raise BadRequest("insufficient parameters")
        # name comes from the URL: only dispatch to registered commands,
        # never to arbitrary Board attributes.
        if name not in get_board(boardid).commands:
            raise NotFound(f"unknown command {name}")

        def job(b):
            try:
                c = getattr(b, name)
                if c:
                    c(value)
            except Exception as e:
                raise_failure(boardid, name, e)
            return snapshot_pins(b)

        return run_on_board(boardid, job)


class CommandList(Resource):
    def get(self, boardid):
        b = find_board(boardid)
        if b:
            return b.commands
        return {}


class PinView(Resource):
    def get(self, boardid, pinid):
        b = find_board(boardid)
        if b:
            return b.pins.get(pinid, {})
        return {}

    def put(self, boardid, pinid):
        args = rparser.parse_args()
        value = args.get("value")
        if value is None:
            raise BadRequest("insufficient parameters")

        def job(b):
            p = b.pins.get(pinid)
            if p is None:
                raise NotFound(f"unknown pin {pinid}")
            p.set(value)
            return dict(p)

        return run_on_board(boardid, job)


class PinList(Resource):
    def get(self, boardid):
        b = find_board(boardid)
        if b:
            return b.pins
        return {}


class PortView(Resource):
    def get(self, boardid, portid):
        b = find_board(boardid)
        if b:
            return b.ports.get(portid, {})
        return {}


class PortList(Resource):
    def get(self, boardid):
        b = find_board(boardid)
        if b:
            return b.ports
        return {}


api.add_resource(BoardList, "/")
api.add_resource(BoardView, "/<boardid>")
api.add_resource(PinView, "/<boardid>/pin/<pinid>")
api.add_resource(PinList, "/<boardid>/pin")
api.add_resource(QuickMethodView, "/<boardid>/quick/<name>")
api.add_resource(QuickMethodList, "/<boardid>/quick")
api.add_resource(PortView, "/<boardid>/port/<portid>")
api.add_resource(PortList, "/<boardid>/port")
api.add_resource(CommandView, "/<boardid>/command/<name>")
api.add_resource(CommandList, "/<boardid>/command")


def run_service(serials, tac_config_path, hostname="0.0.0.0", port=5000):
    global tac_config
    tac_config = tac_config_path
    for serial in serials:
        b = Board.create_board(serial, tac_config_path)
        if b is None:
            logger.warning(f"Board {serial} not found, will retry on first request")
        boards.update({serial: b})
        executors[serial] = ThreadPoolExecutor(
            max_workers=1, thread_name_prefix=f"board-{serial}"
        )

    run_simple(hostname, port, app, threaded=True)
