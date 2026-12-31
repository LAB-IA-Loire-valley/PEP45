"""Run a revision in a network namespace with only two inference endpoints."""

import http.client
import json
import os
import socketserver
import subprocess
import tempfile
import threading
from contextlib import ExitStack
from http.server import BaseHTTPRequestHandler
from pathlib import Path

HERE = Path(__file__).resolve().parent


class Inference(BaseHTTPRequestHandler):
    def log_message(self, *_):
        pass

    def do_GET(self):
        if self.server.role != "surya" or self.path not in ("/health", "/v1/models"):
            self.send_error(403)
            return
        self.forward(None)

    def do_POST(self):
        path = "/api/generate" if self.server.role == "qwen" else "/v1/chat/completions"
        if self.path != path:
            self.send_error(403)
            return
        try:
            size = int(self.headers.get("Content-Length", "0"))
            if not 0 < size <= 64 * 1024 * 1024:
                raise ValueError
            body = self.rfile.read(size)
            payload = json.loads(body)
            if self.server.role == "qwen" and payload.get("model") != self.server.model:
                raise ValueError
            if payload.get("stream"):
                raise ValueError
        except (ValueError, AttributeError):
            self.send_error(400)
            return
        self.forward(body)

    def forward(self, body):
        connection = http.client.HTTPConnection(
            "127.0.0.1", self.server.port, timeout=360
        )
        try:
            connection.request(
                self.command, self.path, body, {"Content-Type": "application/json"}
            )
            result = connection.getresponse()
            data = result.read()
            self.send_response(result.status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)
        finally:
            connection.close()


def proxy(stack, sockets, role, port, model):
    server = stack.enter_context(
        socketserver.ThreadingUnixStreamServer(str(sockets / role), Inference)
    )
    server.role, server.port, server.model = role, int(port), model
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    stack.callback(server.shutdown)


def sandbox_command(settings, folder, sockets, key):
    output = folder / "resultats"
    output.mkdir(mode=0o700)
    mounts = {
        "/usr": "/usr",
        "/lib": "/lib",
        "/lib64": "/lib64",
        "/etc/fonts": "/etc/fonts",
        "/etc/libreoffice": "/etc/libreoffice",
        "/etc/ld.so.cache": "/etc/ld.so.cache",
        "/etc/alternatives": "/etc/alternatives",
        "/corpus/entrees": Path(settings["CORPUS"]) / "entrees",
        "/corpus/profils.json": Path(settings["CORPUS"]) / "profils.json",
        "/runtime": settings["PYTHON"],
        "/packages": settings["PACKAGES"],
        "/surya": settings["SURYA_PACKAGES"],
        "/node": settings["NODE"],
        "/fonts": settings["FONTS"],
        "/source": folder / "source",
        "/sockets": sockets,
        "/runner.py": HERE / "runner.py",
        "/source/server/reading-engine/node_modules": settings["NODE_MODULES"],
        "/etc/pep-fonts.conf": HERE / "fonts.conf",
    }
    cmd = [
        "bwrap",
        "--unshare-all",
        "--die-with-parent",
        "--new-session",
        "--clearenv",
        "--proc",
        "/proc",
        "--dev",
        "/dev",
        "--tmpfs",
        "/tmp",
        "--dir",
        "/home",
        "--symlink",
        "usr/bin",
        "/bin",
        "--symlink",
        "usr/sbin",
        "/sbin",
    ]
    for target, source in mounts.items():
        cmd.extend(["--ro-bind", str(source), target])
    cmd.extend(["--bind", str(output), "/resultats", "--chdir", "/source/server"])
    environment = {
        "HOME": "/home",
        "PATH": "/node/bin:/usr/bin:/bin",
        "LANG": "C.UTF-8",
        "FONTCONFIG_FILE": "/etc/pep-fonts.conf",
        "PYTHONDONTWRITEBYTECODE": "1",
        "PYTHONPATH": "/source/server:/packages",
        "PEP45_DATABASE_URL": "sqlite:////resultats/pep.sqlite3",
        "PEP45_STORAGE_DIR": "/resultats/taches",
        "PEP45_SURYA_PORT": "11441",
        "PEP45_QWEN_PORT": "11436",
        "PEP45_SURYA_PYTHON": "/surya-python",
        "PEP45_QWEN_MODEL": settings["QWEN_MODEL"],
        "PEP45_QWEN_TIMEOUT_SECONDS": "360",
        "PEP45_TESSERACT_BIN": "/absent/tesseract",
    }
    if "LIBREOFFICE_DIR" in settings:
        office = Path(settings["LIBREOFFICE_DIR"])
        executable = office / "program" / "soffice"
        if not executable.is_file() or not os.access(executable, os.X_OK):
            raise ValueError("LibreOffice de recette indisponible.")
        cmd.extend(
            [
                "--ro-bind",
                str(office),
                "/opt/office",
                "--symlink",
                "/opt/office/program/soffice",
                "/opt/bin/libreoffice",
            ]
        )
        environment["PATH"] = "/opt/bin:" + environment["PATH"]
    for name, value in environment.items():
        cmd.extend(["--setenv", name, value])
    cmd.extend(
        [
            "--ro-bind",
            str(HERE / "surya-python"),
            "/surya-python",
            "--ro-bind",
            str(HERE / "launch.sh"),
            "/launch.sh",
            "/bin/sh",
            "/launch.sh",
            key,
        ]
    )
    return cmd


def run_isolated(settings, folder, key):
    with ExitStack() as stack:
        sockets = Path(
            stack.enter_context(tempfile.TemporaryDirectory(prefix="pep-", dir="/tmp"))
        )
        for role in ("surya", "qwen"):
            proxy(
                stack,
                sockets,
                role,
                settings[role.upper() + "_PORT"],
                settings["QWEN_MODEL"],
            )
        cmd = sandbox_command(settings, folder, sockets, key)
        with (folder / "recette.log").open("xb") as log:
            result = subprocess.run(
                cmd,
                stdout=log,
                stderr=subprocess.STDOUT,
                timeout=7200,
                env={"PATH": "/usr/bin:/bin"},
            )
        if result.returncode:
            raise RuntimeError("Échec du benchmark.")
        report = json.loads((folder / "resultats" / "rapport.json").read_text())
        if report["reussites"] != 10 or report["revision"] != key:
            raise ValueError("Rapport incomplet.")
