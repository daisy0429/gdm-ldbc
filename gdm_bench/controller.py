# -*- coding: utf-8 -*-
"""controller.py — Controllers for GDM operations and reports."""

from pathlib import Path
import os
import json
import subprocess

from gdm_bench import parser
from gdm_bench import setting
from gdm_bench.utils import logger, jinja_dump, run_process
from gdm_bench.common.base import BaseScenario
from gdm_bench import utils


class PreflightError(Exception):
    """Raised when health check preflight fails."""

    pass


class BaseController(object):
    def __init__(
        self,
        data_folder=None,
        space=None,
        user=None,
        password=None,
        host=None,
        port_bolt=None,
        port_http=None,
        graph=None,
    ):
        self.workspace_path = setting.WORKSPACE_PATH
        self.data_folder = data_folder or setting.DATA_FOLDER
        self.data_folder = Path(self.data_folder)
        self.space = space or setting.GDM_SPACE
        self.user = user or setting.GDM_USER
        self.password = password or setting.GDM_PASSWORD
        self.host = host or setting.GDM_HOST
        self.port_bolt = port_bolt or setting.GDM_PORT_BOLT
        self.port_http = port_http or setting.GDM_PORT_HTTP
        self.graph = graph or setting.GDM_GRAPH


class GDMController(BaseController):
    """Controller for gdm-admin operations: space create, graph create, import."""

    def __init__(
        self,
        data_folder=None,
        space=None,
        user=None,
        password=None,
        host=None,
        port_bolt=None,
        port_http=None,
        port_admin=None,
        port_grpc=None,
        graph=None,
        gdm_admin_bin=None,
    ):
        super().__init__(
            data_folder=data_folder,
            space=space,
            user=user,
            password=password,
            host=host,
            port_bolt=port_bolt,
            port_http=port_http,
            graph=graph,
        )
        # port_grpc 优先, 其次 port_admin, 最后使用配置默认值
        self.port_grpc = port_grpc or port_admin or setting.GDM_PORT_GRPC
        self.port_admin = self.port_grpc
        self.gdm_admin_bin = gdm_admin_bin or setting.GDM_ADMIN_BIN

    def _exec(self, subcmd):
        cmd = [
            self.gdm_admin_bin,
            "-H",
            self.host,
            "-P",
            str(self.port_admin),
            "-u",
            self.user,
            "-p",
            self.password,
        ] + subcmd
        logger.info("Running: %s", " ".join(cmd))
        return run_process(cmd)

    def create_space(self, space_id=None, shards=3, rf=1):
        space_id = space_id or self.space
        return self._exec(
            [
                "catalog",
                "space",
                "create",
                "--space-id",
                space_id,
                "--shard-count",
                str(shards),
                "--replication-factor",
                str(rf),
            ]
        )

    def create_graph(self, space_id=None, graph_name=None):
        space_id = space_id or self.space
        graph_name = graph_name or self.graph
        return self._exec(
            [
                "catalog",
                "graph",
                "create",
                "--space-id",
                space_id,
                "-g",
                graph_name,
            ]
        )

    def import_data(self, manifest_path, bulk=True, validate=True, dry_run=False):
        cmd = [
            self.gdm_admin_bin,
            "-H",
            self.host,
            "-P",
            str(self.port_admin),
            "-u",
            self.user,
            "-p",
            self.password,
            "import",
            "--manifest",
            manifest_path,
        ]
        if bulk:
            cmd.append("--bulk")
        if validate:
            cmd.append("--validate")
        if dry_run:
            cmd.append("--dry-run")
        logger.info("Running: %s", " ".join(cmd))
        return run_process(cmd)

    def dump_manifest(self):
        """Generate manifest.toml from LDBC CSV data."""
        p = parser.Parser(parser.GDMDumper, self.data_folder)
        dumper = p.parse()
        kwargs = {
            "space": self.space,
            "graph": self.graph,
        }
        return dumper.dump(**kwargs)


class HealthController(object):
    """Health check preflight controller."""

    def __init__(self, host=None, port_http=None, port_bolt=None):
        self.host = host or setting.GDM_HOST
        self.port_http = port_http or setting.GDM_PORT_HTTP
        self.port_bolt = port_bolt or setting.GDM_PORT_BOLT

    def preflight(self, strict=False):
        script = setting.WORKSPACE_PATH / "scripts" / "health-check.sh"
        env = os.environ.copy()
        env["GDM_HOST"] = self.host
        env["GDM_PORT_HTTP"] = str(self.port_http)
        env["GDM_PORT_BOLT"] = str(self.port_bolt)
        result = subprocess.run(
            ["bash", str(script)],
            env=env,
            capture_output=True,
            text=True,
        )
        if result.returncode != 0:
            logger.error("Health check failed:\n%s", result.stdout + result.stderr)
            if strict:
                raise PreflightError("Health check failed")
            return False
        logger.info("Health check passed")
        return True


class DumpController(object):
    """Report controller for exporting and serving benchmark results."""

    def __init__(self):
        pass

    def export(self, folder, output, filetype):
        if filetype == "html":
            self._export_html(folder, output)
        elif filetype == "csv":
            self._export_csv(folder, output)
        else:
            raise Exception("not support filetype: %s" % filetype)

    def _export_html(self, folder, output):
        utils.jinja_dump("report.html.j2", output, {"data": self.get_data(folder)})

    def _export_csv(self, folder, output):
        utils.csv_dump(output, self.get_data(folder))

    def get_data(self, folder):
        data = list()
        if folder is None:
            return data
        package_name = "gdm_bench.scenarios"
        scenarios = utils.load_class(
            package_name, load_all=True, base_class=BaseScenario
        )

        paths = sorted(Path(folder).iterdir(), key=os.path.getmtime)
        case = None
        for file in paths:
            if file.is_dir():
                continue
            n = file.name
            if not n.startswith("result") or not n.endswith(".json"):
                continue
            file_name = n.rstrip(".json")
            parts = file_name.split("_", 2)
            if len(parts) < 3:
                continue
            _, vu, case_name = parts
            if case is not None and case["case"]["name"] != case_name:
                data.append(case)
                case = None
            if case is None:
                case = {}
                case["case"] = {}
                for s in scenarios:
                    if s.name == case_name:
                        case["case"]["stmt"] = s.cql
                        break
                case["case"]["name"] = case_name
                case["k6"] = list()

            file_path = Path(folder) / n
            with open(file_path, "r") as f:
                metric = json.load(f)

            k6 = {}
            k6["vu"] = int(vu)
            k6["report"] = metric
            case["k6"].append(k6)

        if case is not None:
            data.append(case)
        return data

    def serve(self, port=5000):
        import flask

        app = flask.Flask(
            __name__, template_folder=setting.WORKSPACE_PATH / "templates"
        )

        @app.route("/", methods=["GET"])
        def index():
            current_output_name = flask.request.args.get("output", "")
            if current_output_name == "":
                latest = self.get_latest_output()
                if latest is None:
                    return "No output"
                current_output_name = Path(latest).name
            outputs_name = [Path(output).name for output in self.get_all_output()]

            return flask.render_template(
                "report.html.j2",
                data=self.get_data(
                    (setting.WORKSPACE_PATH / "output" / current_output_name).absolute()
                ),
                server=True,
                outputs=outputs_name,
                current_output=current_output_name,
            )

        @app.route("/comparison", methods=["GET"])
        def comparison():
            src = flask.request.args.get("src", "")
            dst = flask.request.args.get("dst", "")
            if src == "":
                src = self.get_latest_output()
            if dst == "":
                dst = self.get_latest_output()
            if src == "" or dst == "":
                return "No src or dst output"
            src_data = self.get_data(
                (setting.WORKSPACE_PATH / "output" / src).absolute()
            )
            dst_data = self.get_data(
                (setting.WORKSPACE_PATH / "output" / dst).absolute()
            )
            outputs_name = [Path(output).name for output in self.get_all_output()]

            return flask.render_template(
                "comparison.html.j2",
                src_data=src_data,
                dst_data=dst_data,
                outputs=outputs_name,
                server=True,
                src_output=src,
                dst_output=dst,
            )

        app.run(host="0.0.0.0", port=port)

    def get_all_output(self):
        output_folder = setting.WORKSPACE_PATH / "output"
        if not output_folder.exists():
            return []
        paths = []
        folders = sorted(output_folder.iterdir(), key=os.path.getmtime)
        for folder in folders:
            if not folder.is_dir():
                continue
            paths.append(folder.absolute())
        return paths

    def get_latest_output(self):
        all = self.get_all_output()
        if len(all) == 0:
            return None
        return self.get_all_output()[-1]
