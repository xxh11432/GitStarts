"""Exercise deploy/init.sql twice against synthetic legacy rows in a fresh, socket-only MySQL 8."""
from pathlib import Path
import os
import secrets
import subprocess
import tempfile
import time

ROOT = Path(__file__).resolve().parent


def check() -> None:
    sql = (ROOT / "init.sql").read_text(encoding="utf-8")
    legacy = sql[:sql.index("-- Android 02:")] + sql[sql.index("-- 用户画像（M6"):]
    with tempfile.TemporaryDirectory(prefix="gs-mysql-") as tmp:
        data = Path(tmp) / "data"
        server = ["mysqld", "--no-defaults", f"--datadir={data}", "--skip-networking",
                  "--mysqlx=OFF", "--skip-log-bin", "--innodb-buffer-pool-size=32M"]
        client = ["mysql", "--no-defaults", "--user=root", "--batch",
                  "--skip-column-names", "--default-character-set=utf8mb4"]
        if os.name == "nt":
            name = "gs" + secrets.token_hex(12)
            server += ["--shared-memory", f"--shared-memory-base-name={name}"]
            client += ["--protocol=MEMORY", f"--shared-memory-base-name={name}"]
        else:
            socket = str(Path(tmp) / "mysql.sock")
            server += [f"--socket={socket}"]
            client += ["--protocol=SOCKET", f"--socket={socket}"]
        subprocess.run([*server, "--initialize-insecure"], check=True, timeout=120)
        proc = subprocess.Popen(server, cwd=tmp)
        env = {k: v for k, v in os.environ.items() if not k.startswith("MYSQL")}

        env["MYSQL_TEST_LOGIN_FILE"] = str(Path(tmp) / "no-login-file")

        def query(statement: str, must_succeed: bool = True) -> subprocess.CompletedProcess:
            result = subprocess.run(client, input=statement, capture_output=True,
                                    encoding="utf-8", errors="replace", env=env, timeout=45)
            if must_succeed and result.returncode:
                raise RuntimeError(result.stderr[:300])
            return result

        try:
            for _ in range(100):
                if proc.poll() is not None:
                    raise RuntimeError("Temporary MySQL failed to start")
                if query("SELECT 1;", False).returncode == 0:
                    break
                time.sleep(0.25)
            else:
                raise RuntimeError("Temporary MySQL did not become ready")
            query("CREATE DATABASE gs_check; USE gs_check;\n" + legacy)
            use = "USE gs_check;\n"
            query(use + """
                INSERT INTO users(id,provider,provider_uid,email)
                    VALUES (41,'github','101','shared@example.invalid'),(42,'github','102','shared@example.invalid');
                INSERT INTO favorites(user_id,repo_id,full_name) VALUES (41,1,'demo/one');
                INSERT INTO conversations(user_id,title,mode) VALUES (41,'demo','chat');
                INSERT INTO usage_daily(user_id,day,chat_count) VALUES (41,CURRENT_DATE,7);
            """)
            query(use + sql)
            query(use + sql)
            rows = query(use + """
                SELECT u.id, i.provider_uid, f.repo_id, c.id, d.chat_count FROM users u
                JOIN user_identities i ON i.user_id = u.id AND i.issuer = 'github.com'
                LEFT JOIN favorites f ON u.id=f.user_id LEFT JOIN conversations c ON u.id=c.user_id
                LEFT JOIN usage_daily d ON u.id=d.user_id ORDER BY u.id;
            """).stdout.strip().splitlines()
            assert rows == ["41\t101\t1\t1\t7", "42\t102\tNULL\tNULL\tNULL"], rows
            insert = "INSERT INTO user_identities(user_id,provider,issuer,provider_uid,verified_at,created_at) VALUES"
            query(use + insert + "(41,'phone','e164',REPEAT('a',64),NOW(),NOW());")
            for row in ["(42,'phone','e164',REPEAT('a',64),NOW(),NOW())",
                        "(41,'phone','e164',REPEAT('b',64),NOW(),NOW())"]:
                result = query(use + insert + row + ";", False)
                assert result.returncode and "1062" in result.stderr, result.stderr
            query(use + "DELETE FROM users WHERE id=41;")
            assert query(use + "SELECT COUNT(*) FROM user_identities WHERE user_id=41;").stdout.strip() == "0"
            print("PASS: replay, ownership, same-email separation, both unique constraints, cascade")
        finally:
            if proc.poll() is None:
                query("SHUTDOWN;", False)
                try:
                    proc.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    proc.terminate()
                    proc.wait(timeout=10)


if __name__ == "__main__":
    check()
