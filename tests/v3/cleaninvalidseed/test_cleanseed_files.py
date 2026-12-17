import os
import time
from pathlib import Path

import pytest

from conftest import core, files


def source(tmp_path):
    root = (tmp_path / "movie").resolve()
    root.mkdir()
    used, orphan = root / "Used", root / "Orphan"
    used.mkdir(); orphan.mkdir()
    (used / "a.mkv").write_bytes(b"used")
    (orphan / "b.mkv").write_bytes(b"orphan")
    mapping = {"root": str(root), "aliases": ["/qb/movie", "/tr/movie"]}
    tasks = [{"service": "TR", "paths": ["/tr/movie/Used/a.mkv"]}]
    return root, used, orphan, mapping, tasks


def test_shared_nested_file_is_protected_and_orphan_is_reviewed_without_mutation(tmp_path):
    root, used, orphan, mapping, tasks = source(tmp_path)
    rows, warnings = files.inspect_sources([mapping], tasks, core.config_values({}), time.time() + 11 * 86400)
    assert [r["name"] for r in rows] == ["Orphan"] and not warnings
    assert (used / "a.mkv").read_bytes() == b"used" and (orphan / "b.mkv").read_bytes() == b"orphan"
    assert not (root / files.TRASH).exists()


def test_parent_task_protects_entire_mapped_subdirectory_even_with_another_child_task(tmp_path):
    root, used, orphan, mapping, _ = source(tmp_path)
    mapping['aliases'] = ['/qb/Pack/Disc1']
    tasks = [{'service': 'QB', 'paths': ['/qb/Pack']},
             {'service': 'QB', 'paths': ['/qb/Pack/Disc1/Used/a.mkv']}]
    rows, warnings = files.inspect_sources([mapping], tasks, core.config_values({}), time.time() + 11 * 86400)
    assert not rows and not warnings
    assert (orphan / 'b.mkv').read_bytes() == b'orphan'


def test_recent_directory_descendant_and_partial_download_protect_source(tmp_path):
    root, used, orphan, mapping, tasks = source(tmp_path)
    rows, _ = files.inspect_sources([mapping], tasks, core.config_values({}), time.time())
    assert not rows
    (orphan / "unfinished.!qB").touch()
    rows, warnings = files.inspect_sources([mapping], tasks, core.config_values({}), time.time() + 11 * 86400)
    assert not rows and warnings


def test_symlinked_roots_and_descendants_never_follow_or_move_external_files(tmp_path):
    root, used, orphan, mapping, tasks = source(tmp_path)
    outside = tmp_path / "outside"; outside.write_bytes(b"protected")
    (orphan / "link").symlink_to(outside)
    rows, warnings = files.inspect_sources([mapping], tasks, core.config_values({}), time.time() + 11 * 86400)
    assert not rows and warnings and outside.read_bytes() == b"protected"
    alias = tmp_path / "alias"; alias.symlink_to(root)
    with pytest.raises(ValueError):
        files.root_stat(alias)


def test_quarantine_and_restore_preserve_all_bytes_and_other_hardlink(tmp_path):
    root, used, orphan, mapping, tasks = source(tmp_path)
    library = tmp_path / "library.mkv"; os.link(orphan / "b.mkv", library)
    rows, _ = files.inspect_sources([mapping], tasks, core.config_values({}), time.time() + 11 * 86400)
    row = rows[0]
    entry = {**row, "id": "entry001"}
    entry["trash_path"] = files.move_to_trash(row, entry["id"])
    assert not orphan.exists() and library.read_bytes() == b"orphan"
    assert (Path(entry["trash_path"]) / "b.mkv").read_bytes() == b"orphan"
    files.restore_entry(entry)
    assert (orphan / "b.mkv").read_bytes() == b"orphan" and library.read_bytes() == b"orphan"


def test_changed_content_or_replaced_root_never_moves(tmp_path):
    root, used, orphan, mapping, tasks = source(tmp_path)
    rows, _ = files.inspect_sources([mapping], tasks, core.config_values({}), time.time() + 11 * 86400)
    (orphan / "b.mkv").write_bytes(b"changed")
    with pytest.raises(ValueError):
        files.move_to_trash(rows[0], "changed")
    assert orphan.exists()
    old = root.with_name("original"); root.rename(old); root.mkdir()
    with pytest.raises(ValueError):
        files.move_to_trash(rows[0], "changed")


def test_trash_symlink_is_rejected_and_restore_never_overwrites(tmp_path):
    root, used, orphan, mapping, tasks = source(tmp_path)
    rows, _ = files.inspect_sources([mapping], tasks, core.config_values({}), time.time() + 11 * 86400)
    outside = tmp_path / "external"; outside.mkdir()
    trash = root / files.TRASH; trash.symlink_to(outside)
    with pytest.raises(OSError):
        files.move_to_trash(rows[0], "item")
    assert orphan.exists() and not list(outside.iterdir())
    trash.unlink()
    entry = {**rows[0], "id": "item"}; entry["trash_path"] = files.move_to_trash(rows[0], "item")
    orphan.mkdir(); (orphan / "new.mkv").write_bytes(b"new")
    with pytest.raises(ValueError):
        files.restore_entry(entry)
    assert (orphan / "new.mkv").read_bytes() == b"new"
    assert (Path(entry["trash_path"]) / "b.mkv").read_bytes() == b"orphan"


def test_atomic_move_refuses_a_destination_created_after_the_prior_absence_check(tmp_path):
    root = tmp_path.resolve()
    (root / "source").write_bytes(b"source")
    (root / "destination").write_bytes(b"new concurrent content")
    fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
    try:
        with pytest.raises(FileExistsError):
            files._move_no_replace(fd, "source", fd, "destination")
    finally:
        os.close(fd)
    assert (root / "source").read_bytes() == b"source"
    assert (root / "destination").read_bytes() == b"new concurrent content"


def test_cancelled_file_move_preserves_source(tmp_path):
    root, used, orphan, mapping, tasks = source(tmp_path)
    rows, _ = files.inspect_sources([mapping], tasks, core.config_values({}), time.time() + 11 * 86400)
    with pytest.raises(ValueError):
        files.move_to_trash(rows[0], "cancelled", stopped=lambda: True)
    assert (orphan / "b.mkv").read_bytes() == b"orphan"


@pytest.mark.parametrize('change', ['symlink', 'foreign_target', 'missing_both', 'root_replaced'])
def test_reconciliation_preserves_uncertain_entries_without_following_or_mutating_them(tmp_path, change):
    root, used, orphan, mapping, tasks = source(tmp_path)
    rows, _ = files.inspect_sources([mapping], tasks, core.config_values({}), time.time() + 11 * 86400)
    entry = {**rows[0], 'id': 'pending', 'trash_path': str(root / files.TRASH / 'pending')}
    trash = root / files.TRASH
    if change == 'symlink':
        outside = tmp_path / 'outside'; outside.mkdir()
        trash.symlink_to(outside)
    elif change == 'foreign_target':
        trash.mkdir(); (trash / 'pending').write_bytes(b'foreign')
    elif change == 'missing_both':
        orphan.rename(root / 'elsewhere')
    else:
        root.rename(tmp_path / 'previous-root'); root.mkdir()
    assert files.reconcile_entry(entry) == 'uncertain'
    if change == 'foreign_target':
        assert (trash / 'pending').read_bytes() == b'foreign'
        assert (orphan / 'b.mkv').read_bytes() == b'orphan'


def test_task_data_inspection_handles_missing_partial_restored_empty_mount_and_permission_errors(tmp_path):
    root = tmp_path / "downloads"
    root.mkdir()
    present_file = root / "Present" / "a.mkv"
    present_file.parent.mkdir()
    present_file.write_bytes(b"ok")
    partial_dir = root / "Partial"
    partial_dir.mkdir()
    (partial_dir / "part1.mkv").write_bytes(b"ok")

    mapping = {"root": str(root), "aliases": ["/tr/downloads"]}
    config = core.config_values({"downloaders": ["TR"]})
    tracker = [{"announce": "https://pt.example/announce", "has_announced": True, "last_announce_succeeded": True, "last_announce_result": "Success"}]

    t_present = core.task_record({"hashString": "h1", "name": "Present", "status": "seeding", "percentDone": 1.0, "downloadDir": "/tr/downloads", "addedDate": 1, "secondsSeeding": 900000, "error": 0}, "transmission", "TR", files=[{"name": "Present/a.mkv"}], trackers=tracker)
    t_missing = core.task_record({"hashString": "h2", "name": "Missing", "status": "seeding", "percentDone": 1.0, "downloadDir": "/tr/downloads", "addedDate": 1, "secondsSeeding": 900000, "error": 0}, "transmission", "TR", files=[{"name": "Missing/gone.mkv"}], trackers=tracker)
    t_partial = core.task_record({"hashString": "h3", "name": "Partial", "status": "seeding", "percentDone": 1.0, "downloadDir": "/tr/downloads", "addedDate": 1, "secondsSeeding": 900000, "error": 0}, "transmission", "TR", files=[{"name": "Partial/part1.mkv"}, {"name": "Partial/part2.mkv"}], trackers=tracker)
    t_paused = core.task_record({"hashString": "h4", "name": "PausedMissing", "status": "stopped", "percentDone": 1.0, "downloadDir": "/tr/downloads", "addedDate": 1, "secondsSeeding": 900000, "error": 0}, "transmission", "TR", files=[{"name": "PausedMissing/gone.mkv"}], trackers=tracker)
    t_incomplete = core.task_record({"hashString": "h5", "name": "Incomplete", "status": "downloading", "percentDone": 0.5, "downloadDir": "/tr/downloads", "addedDate": 1, "secondsSeeding": 0, "error": 0}, "transmission", "TR", files=[{"name": "Incomplete/gone.mkv"}], trackers=tracker)
    tasks = [t_present, t_missing, t_partial, t_paused, t_incomplete]

    states, warnings = files.inspect_task_data([mapping], tasks)
    assert not warnings
    rows = {r["name"]: r for r in core.classify(tasks, config, data_states=states)}
    assert rows["Present"]["status"] == "healthy" and rows["Present"]["data_status"] == "present"
    assert rows["Missing"]["status"] == "warning" and rows["Missing"]["data_status"] == "missing"
    assert "Tracker 正常／数据缺失" in rows["Missing"]["reason"]
    assert rows["Partial"]["status"] == "warning" and rows["Partial"]["data_status"] == "partial"
    assert "Tracker 正常／部分数据缺失" in rows["Partial"]["reason"]
    assert rows["PausedMissing"]["status"] == "protected" and rows["PausedMissing"]["data_status"] == "missing"
    assert rows["Incomplete"]["status"] == "protected" and rows["Incomplete"]["data_status"] == "missing"

    # File restored -> returns to healthy / present
    (root / "Missing").mkdir()
    (root / "Missing" / "gone.mkv").write_bytes(b"restored")
    restored_states, _ = files.inspect_task_data([mapping], [t_missing, t_present])
    restored_rows = {r["name"]: r for r in core.classify([t_missing, t_present], config, data_states=restored_states)}
    assert restored_rows["Missing"]["status"] == "healthy" and restored_rows["Missing"]["data_status"] == "present"

    # Empty mount directory (simulating unmounted volume) -> unverified, never false missing
    empty_mount = tmp_path / "empty_vol"
    empty_mount.mkdir()
    empty_mapping = {"root": str(empty_mount), "aliases": ["/tr/empty"]}
    t_empty = core.task_record({"hashString": "h6", "name": "Unmounted", "status": "seeding", "percentDone": 1.0, "downloadDir": "/tr/empty", "addedDate": 1, "secondsSeeding": 900000, "error": 0}, "transmission", "TR", files=[{"name": "Unmounted/a.mkv"}], trackers=tracker)
    empty_states, empty_warnings = files.inspect_task_data([empty_mapping], [t_empty])
    assert empty_warnings and "挂载目录为空" in empty_warnings[0]
    empty_row = core.classify([t_empty], config, data_states=empty_states)[0]
    assert empty_row["status"] == "healthy" and empty_row["data_status"] == "unverified"

    # Permission error on subdirectory -> unverified (if not root)
    if os.geteuid() != 0:
        locked = root / "Locked"
        locked.mkdir()
        (locked / "secret.mkv").write_bytes(b"x")
        os.chmod(locked, 0o000)
        try:
            t_locked = core.task_record({"hashString": "h7", "name": "Locked", "status": "seeding", "percentDone": 1.0, "downloadDir": "/tr/downloads", "addedDate": 1, "secondsSeeding": 900000, "error": 0}, "transmission", "TR", files=[{"name": "Locked/secret.mkv"}], trackers=tracker)
            locked_states, _ = files.inspect_task_data([mapping], [t_present, t_locked])
            locked_rows = {r["name"]: r for r in core.classify([t_present, t_locked], config, data_states=locked_states)}
            assert locked_rows["Locked"]["status"] == "healthy" and locked_rows["Locked"]["data_status"] == "unverified"
        finally:
            os.chmod(locked, 0o700)
