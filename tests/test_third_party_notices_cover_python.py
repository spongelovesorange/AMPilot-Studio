"""The licences this product has to state are stated.

NOTICE said dependency licences were written by `npm run build`. That generator reads
package-lock.json and walks node_modules, so it covered the interface and nothing else --
and the science is on the Python side. Biopython computes every net charge and isoelectric
point here, through its Bjellqvist pKa model, and scikit-learn is what the eight bundled
regressors are. Neither appeared in any notice file.

For an iGEM submission attribution is judged, and under Apache-2.0 the NOTICE is a term
rather than a courtesy. So this is a test rather than a one-off fix: a dependency added to
requirements.txt without its licence reaching the file fails here.
"""
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NOTICES = ROOT / "THIRD_PARTY_NOTICES.python.txt"


def requirements():
    names = []
    for line in (ROOT / "requirements.txt").read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        for separator in ("==", ">=", "<=", "~=", ">", "<", "["):
            if separator in line:
                line = line.split(separator)[0]
                break
        names.append(line.strip())
    return sorted(set(names), key=str.lower)


def test_every_requirement_is_in_the_notices():
    said = NOTICES.read_text().lower()
    missing = [name for name in requirements() if name.lower() not in said]
    assert not missing, f"no licence recorded for: {', '.join(missing)}"


def test_the_two_that_do_the_science_carry_their_licence_text():
    """A declared licence string is not a licence. These two are what the numbers rest on."""
    said = NOTICES.read_text()
    assert "Biopython License Agreement" in said
    # Its own section, not everything after the last mention of it -- scikit-learn's entry
    # ends by reproducing the licences of the libraries it bundles, and reading into those
    # would pass on somebody else's text.
    section = section_for("scikit-learn", said)
    assert "BSD" in section, "scikit-learn's own licence text is not in its entry"


def section_for(name, document):
    start = document.index("\n" + name + " ")
    end = document.find("\n---", start)
    return document[start:end if end > 0 else len(document)]


def _generator():
    import importlib.util
    spec = importlib.util.spec_from_file_location(
        "notices_generator", ROOT / "tools" / "python_third_party_notices.py")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_file_is_not_stale():
    """Generated from the installed environment, so it drifts silently unless something
    checks. The generator's own --check is the thing that knows -- and on a platform other
    than the one that wrote the file it says so instead, which is why this passes in CI."""
    result = subprocess.run([sys.executable, "tools/python_third_party_notices.py", "--check"],
                            cwd=ROOT, capture_output=True, text=True)
    assert result.returncode == 0, result.stderr or result.stdout


def test_notice_points_at_both_files():
    notice = (ROOT / "NOTICE").read_text()
    assert "THIRD_PARTY_NOTICES.python.txt" in notice
    assert "Biopython" in notice and "scikit-learn" in notice


def test_a_requirement_is_pinned_to_one_version():
    """The licence text comes from the version that is installed, so a range makes this file
    unreproducible: whoever regenerates it next gets whatever pip resolved that day. Three
    entries were added as ranges and the committed notices stopped matching a fresh install."""
    loose = [name for name in (line.strip() for line in (ROOT / "requirements.txt").read_text().splitlines())
             if name and not name.startswith("#") and "==" not in name]
    assert not loose, "not pinned to one version: " + ", ".join(loose)


def test_the_committed_file_says_which_platform_wrote_it(monkeypatch):
    """Without that line the check below cannot tell "another platform" from "out of date"."""
    assert _generator().platform_of(NOTICES.read_text()), \
        "the committed notices do not record a platform"


def test_the_check_judges_staleness_only_where_the_file_was_written(monkeypatch, tmp_path, capsys):
    """numpy and scipy vendor OpenBLAS, libquadmath and gfortran into their wheels, and which
    ones differ by platform -- so a file written on macOS cannot match one rendered on
    manylinux, and CI failed the pipeline over a correct file.

    Both platforms here are made up and the file is a temporary one this test renders, because
    the first version of this test compared the committed file against a fresh render and
    passed only on the machine that had generated it -- the same mistake, in the test for it.
    """
    module = _generator()
    out = tmp_path / "THIRD_PARTY_NOTICES.python.txt"
    monkeypatch.setattr(module, "OUT", out)
    monkeypatch.setattr(sys, "argv", ["notices", "--check"])

    monkeypatch.setattr(module, "PLATFORM", "the-platform-that-wrote-it")
    out.write_text(module.render())
    assert module.main() == 0, "a file this platform just wrote is not stale"

    out.write_text(module.render() + "\na package nobody generated\n")
    assert module.main() == 1, "a stale file on its own platform has to fail"
    assert "out of date" in capsys.readouterr().err

    monkeypatch.setattr(module, "PLATFORM", "somewhere-else-entirely")
    assert module.main() == 0, "another platform cannot judge it, so it must not fail"
    assert "staleness cannot be checked" in capsys.readouterr().err
