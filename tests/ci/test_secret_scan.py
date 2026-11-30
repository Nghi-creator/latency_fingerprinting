import json
import subprocess

from tests.ci.secret_scan import main


def test_secret_scan_reports_only_filenames(tmp_path, monkeypatch, capsys):
    subprocess.run(["git", "init", "--quiet", str(tmp_path)], check=True)  # noqa: S603, S607
    filename = "config with\nnewline.txt"
    token = "_".join(["ghp", "a" * 30])
    (tmp_path / filename).write_text(f"credential={token}\n")
    subprocess.run(  # noqa: S603 - test-owned filename and repository
        ["git", "add", "--", filename],  # noqa: S607 - system Git in test repository
        cwd=tmp_path,
        check=True,
    )
    monkeypatch.chdir(tmp_path)
    assert main() == 1
    output = capsys.readouterr().out
    assert json.dumps([filename]) in output
    assert token not in output
    (tmp_path / filename).write_text("ordinary configuration\n")
    assert main() == 0


def test_secret_scan_fails_closed(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main() == 2
    assert capsys.readouterr().out.strip() == "Tracked secret scan could not complete."
