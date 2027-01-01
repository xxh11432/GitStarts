import json

from worker.chunk import Chunk, chunk_markdown, contextual_embedding_text, estimate_tokens
from worker.fetch_docs import clean_markdown, extract_manifest_summary


def test_estimate_tokens_counts_cjk_and_words() -> None:
    assert estimate_tokens("中文") == 2
    assert estimate_tokens("hello world") == 2
    assert estimate_tokens("") == 0


def test_chunk_markdown_splits_sections_and_is_stable() -> None:
    body = "\n\n".join(f"这是第 {index} 段说明，介绍安装与使用方式。" for index in range(80))
    content = f"# 项目\n\n简介\n\n## 安装\n\n{body}\n\n## 配置\n\n{body}"
    chunks = chunk_markdown(
        content, target_tokens=60, min_tokens=30, max_tokens=100, overlap_tokens=10
    )
    assert chunks
    assert {chunk.section for chunk in chunks} >= {"安装", "配置"}
    assert all(chunk.content for chunk in chunks)
    assert all(chunk.token_count <= 140 for chunk in chunks)

    again = chunk_markdown(
        content, target_tokens=60, min_tokens=30, max_tokens=100, overlap_tokens=10
    )
    assert [chunk.chunk_hash for chunk in chunks] == [chunk.chunk_hash for chunk in again]


def test_chunk_markdown_empty() -> None:
    assert chunk_markdown("   \n\n") == []


def test_chunk_markdown_caps_pathological_long_lines() -> None:
    # requirements.txt 的哈希长行会让 token 估算严重低估，必须按字符兜底硬切
    line = " ".join(["--hash=sha256:" + "a" * 12000, *[f"word{index}" for index in range(30)]])
    chunks = chunk_markdown("## requirements\n\n" + line)
    assert len(chunks) > 1
    assert all(len(chunk.content) <= 4000 for chunk in chunks)
    assert "word29" in "".join(chunk.content for chunk in chunks)


def test_clean_markdown_removes_scripts_and_html() -> None:
    raw = (
        "# Demo\n\n<script>alert(1)</script>\n"
        "<div>hello <b>world</b></div>\n<!-- ignore -->\n"
        "<style>body{}</style>\n<a href='https://example.com'>link</a>"
    )
    cleaned = clean_markdown(raw)
    assert "script" not in cleaned.lower()
    assert "alert" not in cleaned
    assert "<b>" not in cleaned
    assert "ignore" not in cleaned
    assert "hello world" in cleaned
    assert "link" in cleaned


def test_contextual_embedding_text_omits_empty_fields_and_limits_description() -> None:
    chunk = Chunk("Install", "original text", 2, "hash")
    text = contextual_embedding_text(
        chunk,
        {
            "fullName": "owner/repo",
            "language": "Python",
            "topics": ["ai"],
            "description": "x" * 200,
        },
    )
    assert text.startswith("[repo] owner/repo | [lang] Python | [topics] ai | [section] Install\n")
    assert "[desc] " + "x" * 120 in text
    assert text.endswith("\noriginal text")
    empty = contextual_embedding_text(Chunk("", "body", 1, "h"), {})
    assert "[repo]" not in empty and "[lang]" not in empty and "[topics]" not in empty


def test_extract_manifest_summary_supports_manifests_and_tolerates_bad_input() -> None:
    samples = {
        "package.json": '{"dependencies":{"fastapi":"1"}}',
        "pyproject.toml": '[project]\ndependencies=["redis"]',
        "go.mod": 'require github.com/acme/lib v1.0.0',
        "pom.xml": (
            "<dependencies><dependency><artifactId>postgresql</artifactId>"
            "</dependency></dependencies>"
        ),
        "Cargo.toml": '[dependencies]\ntokio="1"',
        "Dockerfile": 'FROM nvidia/cuda:12\nEXPOSE 8080',
        "docker-compose.yaml": 'services:\n  db:\n    image: postgres\n    ports: ["5432:5432"]',
    }
    for filename, content in samples.items():
        summary = extract_manifest_summary(filename, content)
        assert isinstance(summary["dependencies"], list)
        assert isinstance(summary["has_db"], bool)
    assert extract_manifest_summary("package.json", "{")["dependencies"] == []
    many = {"dependencies": {f"dep{i}": "1" for i in range(50)}}
    summary = extract_manifest_summary("package.json", json.dumps(many))
    assert len(summary["dependencies"]) == 40
