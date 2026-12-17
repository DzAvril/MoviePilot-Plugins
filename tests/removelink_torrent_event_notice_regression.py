#!/usr/bin/env python3
"""Regression for RemoveLink issue #68.

Notification text must distinguish emitting a DownloadFileDeleted event from
confirmed torrent deletion, verify whether an active event listener exists, and
never claim torrent deletion when no event was sent or prerequisites are unmet.
"""

from datetime import datetime, timedelta
from pathlib import Path
import os
import runpy
import tempfile
import types


REPO_ROOT = Path(__file__).resolve().parents[1]
_helpers = runpy.run_path(
    str(REPO_ROOT / "tests" / "removelink_rehardlink_same_identity_regression.py"),
    run_name="removelink_test_helpers",
)


def _make_plugin(module, *, delayed: bool):
    plugin = module.RemoveLink()
    plugin._notify = True
    plugin._delete_history = False
    plugin._delete_torrents = True
    plugin._delete_scrap_infos = False
    plugin._custom_scrap_extensions = []
    plugin.exclude_dirs = ""
    plugin.monitor_dirs = ""
    plugin._delayed_deletion = delayed
    plugin._delay_seconds = 30
    plugin.delete_history = lambda path: None
    return plugin


def _run_pair_deletion(module, eventmanager, *, delayed: bool, filename: str):
    plugin = _make_plugin(module, delayed=delayed)
    with tempfile.TemporaryDirectory() as tmp_dir:
        root = Path(tmp_dir)
        source = root / "download" / filename
        link = root / "library" / filename
        source.parent.mkdir()
        link.parent.mkdir()
        source.write_bytes(b"payload")
        os.link(source, link)
        st = source.stat()
        old_time = datetime.now() - timedelta(days=1)
        plugin.file_state = {
            str(source): module.FileInfo(dev=st.st_dev, inode=st.st_ino, add_time=old_time),
            str(link): module.FileInfo(dev=st.st_dev, inode=st.st_ino, add_time=old_time + timedelta(minutes=1)),
        }
        source.unlink()
        if delayed:
            plugin.file_state.pop(str(source))
            task = module.DeletionTask(
                file_path=source,
                deleted_dev=st.st_dev,
                deleted_inode=st.st_ino,
                deleted_add_time=old_time,
                timestamp=datetime.now(),
            )
            plugin._execute_delayed_deletion(task)
        else:
            plugin.handle_deleted(source)
        return plugin.messages, list(eventmanager.calls)


def main():
    # 1. Listener active: delayed & immediate branches report "event sent", never "already deleted".
    for delayed in (True, False):
        module, eventmanager = _helpers["load_removelink_module"]()
        eventmanager.check = lambda etype: True
        messages, calls = _run_pair_deletion(module, eventmanager, delayed=delayed, filename="movie.mkv")
        assert len(calls) == 2, f"expected 2 emitted events, got {calls}"
        assert len(messages) == 1
        text = messages[0][1]["text"]
        assert "已联动删除种子" not in text, text
        assert "已发送联动删种事件（2 条路径，实际结果请在下载器确认）" in text, text

    # 2. No listener active: skip event emission and warn clearly in notification.
    for delayed in (True, False):
        module, eventmanager = _helpers["load_removelink_module"]()
        eventmanager.check = lambda etype: False
        messages, calls = _run_pair_deletion(module, eventmanager, delayed=delayed, filename="movie.mkv")
        assert calls == [], f"expected no events without listener, got {calls}"
        assert len(messages) == 1
        text = messages[0][1]["text"]
        assert "已联动删除种子" not in text, text
        assert "联动删种未生效" in text, text

    # 3. Only scrap files (e.g. .ass): no event emitted and no false torrent deletion claim.
    module, eventmanager = _helpers["load_removelink_module"]()
    eventmanager.check = lambda etype: True
    messages, calls = _run_pair_deletion(module, eventmanager, delayed=True, filename="movie.ass")
    assert calls == [], f"expected no events for scrap files, got {calls}"
    assert len(messages) == 1
    assert "已联动删除种子" not in messages[0][1]["text"]
    assert "未触发联动删种事件" in messages[0][1]["text"]

    # 4. Event dispatch exception: caught cleanly and surfaced in notification.
    module, eventmanager = _helpers["load_removelink_module"]()
    eventmanager.check = lambda etype: True
    def broken_send(etype, data):
        raise RuntimeError("boom")
    eventmanager.send_event = broken_send
    messages, _ = _run_pair_deletion(module, eventmanager, delayed=False, filename="movie.mkv")
    assert len(messages) == 1
    assert "联动删种事件发送失败" in messages[0][1]["text"]

    # 5. Directory delete event also respects listener check.
    module, eventmanager = _helpers["load_removelink_module"]()
    eventmanager.check = lambda etype: False
    plugin = _make_plugin(module, delayed=True)
    handler = module.FileMonitorHandler("/media", plugin)
    handler.on_deleted(types.SimpleNamespace(src_path="/media/folder", is_directory=True))
    assert eventmanager.calls == []

    print("PASS: RemoveLink torrent delete event notices and listener checks (#68)")


if __name__ == "__main__":
    main()
