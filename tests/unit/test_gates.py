"""The public-safety gate scripts (plan 13.3), exercised on throwaway git repos."""

PLANT = "PLANTED_TEST_STRING_7f3a"


def _patterns(repo):
    repo.write("../patterns.txt", PLANT + "\n")
    return {"PATTERNS_FILE": str(repo.path.parent / "patterns.txt")}


def test_forbidden_fails_on_plant_and_hides_term(repo, scripts):
    repo.write("a.txt", f"hello {PLANT} world\n")
    repo.commit()
    r = repo.run(["bash", str(scripts / "forbidden_strings.sh")], _patterns(repo))
    assert r.returncode != 0
    assert "a.txt:1" in r.stderr
    assert PLANT not in r.stdout + r.stderr


def test_forbidden_flags_commit_message(repo, scripts):
    repo.write("a.txt", "clean\n")
    repo.commit(f"msg {PLANT}")
    r = repo.run(["bash", str(scripts / "forbidden_strings.sh")], _patterns(repo))
    assert r.returncode != 0 and "commit " in r.stderr
    assert PLANT not in r.stdout + r.stderr


def test_forbidden_passes_when_clean(repo, scripts):
    repo.write("a.txt", "nothing here\n")
    repo.commit()
    r = repo.run(["bash", str(scripts / "forbidden_strings.sh")], _patterns(repo))
    assert r.returncode == 0


def test_forbidden_fails_closed_without_patterns(repo, scripts):
    repo.write("a.txt", "x\n")
    repo.commit()
    r = repo.run(["bash", str(scripts / "forbidden_strings.sh")])
    assert r.returncode != 0
    r = repo.run(["bash", str(scripts / "forbidden_strings.sh")], {"FORBIDDEN_SKIP_REASON": "fork"})
    assert r.returncode == 0 and "SKIPPED" in r.stdout


def test_secret_regex_catches_token_not_word(repo, scripts):
    fake = "nvapi-" + "A1b2C3d4" * 5
    repo.write("a.txt", f"key = {fake}\n")
    repo.write("b.txt", "the word nvapi- alone is fine\n")
    repo.commit()
    r = repo.run(["bash", str(scripts / "secret_scan.sh")], {"PATH": "/usr/bin:/bin"})
    assert r.returncode != 0
    assert "a.txt:1" in r.stderr and "b.txt" not in r.stderr
    assert fake not in r.stdout + r.stderr


MANIFEST = "file,path,redistributable\nopen.pdf,open.pdf,yes\nclosed.pdf,closed.pdf,no\n"


def test_public_text_rejects_non_redistributable_quote(repo, scripts):
    repo.write("data/manifest/corpus_de.csv", MANIFEST)
    repo.write(
        "ok.jsonl",
        '{"file": "open.pdf", "quote": "fine"}\n{"file": "Mietvertrag_Mueller.pdf", "text": "x"}\n',
    )
    repo.commit()
    assert repo.run(["python3", str(scripts / "public_text.py")]).returncode == 0
    repo.write("bad.jsonl", '{"file": "closed.pdf", "quote": "secret"}\n')
    repo.commit("more")
    r = repo.run(["python3", str(scripts / "public_text.py")])
    assert r.returncode != 0 and "bad.jsonl:1" in r.stderr


def test_public_text_rejects_long_excerpt_and_missing_hash(repo, scripts):
    repo.write("data/manifest/corpus_de.csv", MANIFEST)
    repo.write("e.jsonl", '{"file": "closed.pdf", "excerpt": "' + "x" * 201 + '", "quote_sha256": "ab"}\n')
    repo.commit()
    assert repo.run(["python3", str(scripts / "public_text.py")]).returncode != 0
    repo.write("e.jsonl", '{"file": "closed.pdf", "excerpt": "short"}\n')
    repo.commit("b")
    assert repo.run(["python3", str(scripts / "public_text.py")]).returncode != 0
    repo.write("e.jsonl", '{"file": "closed.pdf", "excerpt": "short", "quote_sha256": "ab"}\n')
    repo.commit("c")
    assert repo.run(["python3", str(scripts / "public_text.py")]).returncode == 0


def test_honesty_catches_deployed(repo, scripts):
    repo.write("README.md", "Runs locally.\n")
    repo.commit()
    assert repo.run(["bash", str(scripts / "honesty.sh")]).returncode == 0
    repo.write("README.md", "Already deployed at scale.\n")
    repo.commit("b")
    assert repo.run(["bash", str(scripts / "honesty.sh")]).returncode != 0
