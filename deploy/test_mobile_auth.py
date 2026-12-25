"""Run the mobile contract tests with disposable, loopback-only MySQL and Redis.

Run from the repository root with Python 3.10+, JDK 17, Maven, MySQL 8 and Redis 5+ on PATH.
Uses synthetic records, local credentials and a mock email gateway. No Docker or .env access.
"""
from contextlib import contextmanager
from pathlib import Path
import base64
import os
import secrets
import shutil
import socket
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parents[1]


def free_port() -> int:
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@contextmanager
def managed(command: list[str], directory: Path):
    with (directory / "services.log").open("ab") as log:
        process = subprocess.Popen(command, cwd=directory, stdout=log, stderr=log)
        try:
            yield process
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)


def wait_ready(proc, probe):
    for _ in range(120):
        if proc.poll() is not None:
            raise RuntimeError("Temporary service exited")
        if probe():
            return
        time.sleep(0.25)
    raise RuntimeError("Temporary service did not become ready")


def run(directory: Path):
    password, redis_password = secrets.token_hex(24), secrets.token_hex(24)
    my_port = free_port()
    mysql = ["mysqld", "--no-defaults", f"--datadir={directory / 'data'}", "--mysqlx=OFF",
             "--skip-log-bin", "--innodb-buffer-pool-size=32M", "--max-connections=24"]
    subprocess.run([*mysql, "--initialize-insecure", "--skip-networking"], cwd=directory,
                   check=True, timeout=120, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    initialize = directory / "bootstrap.sql"
    initialize.write_text("ALTER USER 'root'@'localhost' IDENTIFIED BY '" + password + "';\n"
                          "CREATE DATABASE gs_mobile_test;\n", encoding="utf-8")
    client = ["mysql", "--no-defaults", "--host=127.0.0.1", "--protocol=TCP", f"--port={my_port}",
              "--user=root", "--default-character-set=utf8mb4", "--connect-timeout=2", "gs_mobile_test"]
    env = {k: v for k, v in os.environ.items() if not k.startswith(
        ("MYSQL", "REDIS_", "SPRING_", "GITHUB_", "MOBILE_GITHUB_", "SMTP_", "AUTH_GITHUB_", "IDENTITY_"))}
    db_env = dict(env, MYSQL_PWD=password, MYSQL_TEST_LOGIN_FILE=str(directory / "none"))

    def query(sql: str):
        return subprocess.run(client, env=db_env, input=sql.encode(), stdout=subprocess.PIPE,
                              stderr=subprocess.PIPE, timeout=25).returncode == 0

    with managed([*mysql, "--bind-address=127.0.0.1", f"--port={my_port}",
                  f"--init-file={initialize}"], directory) as db:
        wait_ready(db, lambda: query("SELECT 1;"))
        initialize.unlink()
        try:
            if not query((ROOT / "deploy/init.sql").read_text(encoding="utf-8")):
                raise RuntimeError("Cannot load schema into empty test database")
            redis_port = free_port()
            config = directory / "test-redis.conf"
            config.write_text(f'bind 127.0.0.1\nport {redis_port}\nrequirepass {redis_password}\n'
                              'save ""\nappendonly no\n', encoding="ascii")

            def ping_redis():
                try:
                    with socket.create_connection(("127.0.0.1", redis_port), timeout=1) as conn:
                        conn.sendall(f"AUTH {redis_password}\r\n".encode())
                        return conn.recv(128).startswith(b"+OK")
                except OSError:
                    return False

            with managed(["redis-server", str(config)], directory) as redis:
                wait_ready(redis, ping_redis)
                env.update(
                    GS_ISOLATED_AUTH_TEST="1", ENVIRONMENT="test", SYNC_ENABLED="false",
                    INTERNAL_TOKEN=secrets.token_hex(24),
                    IDENTITY_LOOKUP_KEY=base64.b64encode(secrets.token_bytes(32)).decode(),
                    IDENTITY_DATA_KEY=base64.b64encode(secrets.token_bytes(32)).decode(),
                    SPRING_DATASOURCE_URL=f"jdbc:mysql://127.0.0.1:{my_port}/gs_mobile_test"
                                          "?useSSL=false&allowPublicKeyRetrieval=true&serverTimezone=Asia/Shanghai",
                    SPRING_DATASOURCE_USERNAME="root", SPRING_DATASOURCE_PASSWORD=password,
                    SPRING_DATA_REDIS_HOST="127.0.0.1", SPRING_DATA_REDIS_PORT=str(redis_port),
                    SPRING_DATA_REDIS_PASSWORD=redis_password,
                )
                subprocess.run([shutil.which("mvn.cmd" if os.name == "nt" else "mvn") or "mvn",
                                "-B", "--no-transfer-progress", "-Dtest=MobileAuthIT", "test"],
                               env=env, cwd=ROOT / "backend", check=True, timeout=240)
        finally:
            if db.poll() is None:
                query("SHUTDOWN;")
                try:
                    db.wait(timeout=10)
                except subprocess.TimeoutExpired:
                    pass


if __name__ == "__main__":
    with tempfile.TemporaryDirectory(prefix="gs-auth-") as temp:
        run(Path(temp))
