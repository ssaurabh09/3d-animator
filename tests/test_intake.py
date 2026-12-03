"""Untrusted downloads: archive limits, model discovery, source.yaml resolution (C§4.1, C§4.4)."""

import os
import stat
import zipfile

import pytest
import yaml

from orchestrator import exitcodes
from orchestrator.character_check import (SOURCE_TEMPLATE, _work_dir, find_licence_page, find_source, input_hashes,
                                          load_source, locate)
from orchestrator.exitcodes import StageError
from orchestrator.main import collect_targets
from orchestrator.settings import load_settings

pytestmark = pytest.mark.unit

CFG = {"max_unzipped_mb": 4096, "max_members": 20000, "max_ratio": 200}


def make_zip(path, members: dict, **info):
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as zf:
        for name, data in members.items():
            zi = zipfile.ZipInfo(name)
            zi.compress_type = zipfile.ZIP_DEFLATED
            for k, v in info.get(name, {}).items():
                setattr(zi, k, v)
            zf.writestr(zi, data)
    return path


def rejected(target, work, cfg=CFG) -> str:
    with pytest.raises(StageError) as exc:
        locate(target, work, cfg)
    assert exc.value.code == exitcodes.INVALID_INPUT
    return str(exc.value)


# --------------------------------------------------------------------------- archives
def test_zip_is_extracted_and_model_found(tmp_path):
    z = make_zip(tmp_path / "dadi.zip", {"char/model.fbx": b"x" * 100, "char/tex.png": b"p"})
    loc = locate(z, tmp_path / "work", CFG)
    assert loc["model"].name == "model.fbx" and loc["name"] == "dadi"


def test_zip_member_limit(tmp_path):
    z = make_zip(tmp_path / "many.zip", {f"f{i}.txt": b"x" for i in range(6)})
    assert "entries" in rejected(z, tmp_path / "w", dict(CFG, max_members=5))


def test_zip_total_size_limit(tmp_path):
    z = make_zip(tmp_path / "big.zip", {"model.fbx": os.urandom(2 << 20)})
    assert "expands to" in rejected(z, tmp_path / "w", dict(CFG, max_unzipped_mb=1))


def test_zip_bomb_ratio(tmp_path):
    z = make_zip(tmp_path / "bomb.zip", {"model.fbx": bytes(4 << 20)})  # 4 MB of zeros -> a few KB
    assert "zip bomb" in rejected(z, tmp_path / "w")
    assert not (tmp_path / "w" / "extracted" / "bomb.zip" / "model.fbx").exists()


def test_small_compressible_files_are_fine(tmp_path):
    z = make_zip(tmp_path / "ok.zip", {"model.obj": b"v 0 0 0\n" * 2000, "model.mtl": bytes(1000)})
    assert locate(z, tmp_path / "w", CFG)["model"].name == "model.obj"


@pytest.mark.parametrize("member", ["../../evil.fbx", "/tmp/evil.fbx"])
def test_zip_path_traversal(tmp_path, member):
    z = make_zip(tmp_path / "trav.zip", {member: b"x"})
    assert "unsafe path" in rejected(z, tmp_path / "w")


def test_zip_symlink_and_encrypted_members(tmp_path):
    link = make_zip(tmp_path / "link.zip", {"model.fbx": b"/etc/passwd"},
                    **{"model.fbx": {"external_attr": (stat.S_IFLNK | 0o777) << 16}})
    assert "symlink" in rejected(link, tmp_path / "w1")
    data = bytearray(make_zip(tmp_path / "enc.zip", {"model.fbx": b"x"}).read_bytes())
    for sig, flag_at in ((b"PK\x03\x04", 6), (b"PK\x01\x02", 8)):  # set the 'encrypted' bit in both headers
        data[data.index(sig) + flag_at] |= 0x1
    (tmp_path / "enc.zip").write_bytes(bytes(data))
    assert "password" in rejected(tmp_path / "enc.zip", tmp_path / "w2")


def test_broken_zips_fail_cleanly(tmp_path):
    full = make_zip(tmp_path / "full.zip", {"char/model.fbx": os.urandom(5000)})
    (tmp_path / "partial.zip").write_bytes(full.read_bytes()[:-200])
    assert "BadZipFile" in rejected(tmp_path / "partial.zip", tmp_path / "w1")
    conflict = make_zip(tmp_path / "conflict.zip", {"char": b"x", "char/model.fbx": b"y"})
    assert "Cannot use conflict.zip" in rejected(conflict, tmp_path / "w2")


def test_unsupported_compression_fails_cleanly(tmp_path, monkeypatch):
    z = make_zip(tmp_path / "d64.zip", {"model.fbx": b"x"})

    def boom(self, *a, **k):
        raise NotImplementedError("That compression method is not supported")

    monkeypatch.setattr(zipfile.ZipFile, "extractall", boom)
    assert "not supported" in rejected(z, tmp_path / "w")


def test_uppercase_zip_in_folder_and_one_nesting_level(tmp_path):
    folder = tmp_path / "rohan"
    folder.mkdir()
    inner = make_zip(tmp_path / "inner.zip", {"deep/model.glb": b"g" * 50})
    make_zip(folder / "Character.ZIP", {"textures.zip": inner.read_bytes(), "readme.txt": b"hi"})
    loc = locate(folder, tmp_path / "w", CFG)
    assert loc["model"].name == "model.glb"


def test_glb_beats_a_larger_source_fbx(tmp_path):
    """Sketchfab layout: the GLB (textures embedded) next to source/*.fbx (textures separate) grades the GLB."""
    folder = tmp_path / "rohan"
    (folder / "source").mkdir(parents=True)
    (folder / "source" / "MAN IN DHOTI.fbx").write_bytes(b"f" * 500)
    (folder / "man.glb").write_bytes(b"g" * 50)
    loc = locate(folder, tmp_path / "w", CFG)
    assert loc["model"].name == "man.glb"


def test_dae_only_is_explained(tmp_path):
    folder = tmp_path / "old"
    folder.mkdir()
    (folder / "model.dae").write_text("<COLLADA/>")
    assert ".dae" in rejected(folder, tmp_path / "w")


def test_input_hashes_cover_models_and_zips(tmp_path):
    folder = tmp_path / "meera"
    folder.mkdir()
    make_zip(folder / "meera.zip", {"m/meera.fbx": b"f" * 10})
    (folder / "notes.txt").write_text("x")
    work = tmp_path / "w"
    locate(folder, work, CFG)
    hashes = input_hashes(folder, work)
    assert set(hashes) == {"meera.zip", os.path.join("meera.zip", "m", "meera.fbx")}
    assert all(len(h) == 64 for h in hashes.values())


# --------------------------------------------------------------------------- source.yaml
def test_template_has_no_name_field():
    data = yaml.safe_load(SOURCE_TEMPLATE)
    assert "name" not in data and {"title", "url", "author", "licence"} <= set(data)


def test_folder_uses_its_own_source(tmp_path):
    (tmp_path / "source.yaml").write_text("licence: CC0\n")
    assert find_source(tmp_path)[0] == tmp_path / "source.yaml"


def test_loose_files_do_not_inherit_a_shared_source(tmp_path):
    """The reviewer's case: a CC-BY-NC zip next to another model's source.yaml must not get its licence."""
    (tmp_path / "dadi.zip").write_bytes(b"z")
    (tmp_path / "rohan_cc_by_nc.zip").write_bytes(b"z")
    (tmp_path / "source.yaml").write_text("licence: CC0\n")
    found, template = find_source(tmp_path / "rohan_cc_by_nc.zip")
    assert found is None and template == tmp_path / "rohan_cc_by_nc.source.yaml"
    (tmp_path / "rohan_cc_by_nc.source.yaml").write_text("licence: CC-BY-NC-4.0\n")
    assert find_source(tmp_path / "rohan_cc_by_nc.zip")[0] == tmp_path / "rohan_cc_by_nc.source.yaml"


def test_single_model_folder_source_applies_to_that_file(tmp_path):
    (tmp_path / "boy.fbx").write_bytes(b"f")
    (tmp_path / "rigged.fbx").write_bytes(b"r")  # the Mixamo donor does not count as a second model
    (tmp_path / "source.yaml").write_text("licence: CC0\n")
    assert find_source(tmp_path / "boy.fbx")[0] == tmp_path / "source.yaml"


def test_yaml_with_colon_in_title_is_a_clear_problem(tmp_path):
    p = tmp_path / "source.yaml"
    p.write_text("title: Dadi: Old Indian Woman (rigged)\nlicence: CC0\n")
    data, problem = load_source(p)
    assert data == {} and "quotes" in problem
    p.write_text("- just\n- a list\n")
    assert load_source(p)[1]
    p.write_text("")
    assert load_source(p) == ({}, None)



def test_licence_page_sits_next_to_the_source_in_use(tmp_path):
    """C§4.1: licence_page.png|jpg|pdf pairs with source.yaml, '<stem>.licence_page.*' with '<stem>.source.yaml'."""
    assert find_licence_page(tmp_path / "source.yaml") == (None, tmp_path / "licence_page.png")
    (tmp_path / "license_page.pdf").write_bytes(b"%PDF")
    assert find_licence_page(tmp_path / "source.yaml")[0] == tmp_path / "license_page.pdf"
    assert find_licence_page(tmp_path / "rohan.source.yaml") == (None, tmp_path / "rohan.licence_page.png")
    (tmp_path / "rohan.licence_page.jpg").write_bytes(b"j")
    assert find_licence_page(tmp_path / "rohan.source.yaml")[0] == tmp_path / "rohan.licence_page.jpg"

# --------------------------------------------------------------------------- targets and work dirs
def test_all_checks_subfolders_only(tmp_path, monkeypatch, capsys):
    monkeypatch.setenv("ASSETS_DIR", str(tmp_path))
    inc = tmp_path / "incoming"
    (inc / "dadi").mkdir(parents=True)
    (inc / "loose.zip").write_bytes(b"z")
    (inc / "README.md").write_text("x")
    (inc / ".DS_Store").write_text("x")
    targets = collect_targets(load_settings(), [], True)
    assert targets == [(inc / "dadi").resolve()]
    assert "skipping loose.zip" in capsys.readouterr().out


def test_same_name_targets_get_separate_work_dirs(tmp_path, monkeypatch):
    monkeypatch.setenv("WORKSPACE_DIR", str(tmp_path / "ws"))
    s = load_settings()
    used = {}
    a = _work_dir(s, tmp_path / "incoming" / "dadi", used)
    b = _work_dir(s, tmp_path / "downloads" / "dadi.zip", used)
    assert a.name == "dadi" and b.name.startswith("dadi-") and a != b
    assert _work_dir(s, tmp_path / "incoming" / "dadi", used) == a
