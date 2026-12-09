from datetime import date

from homesurv import storage


def _clip(root, day, stem, size=10):
    d = root / day
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{stem}.mp4").write_bytes(b"x" * size)
    (d / f"{stem}.jpg").write_bytes(b"j")
    (d / f"{stem}.json").write_text('{"duration": 12.0}')


def test_list_and_delete(tmp_path):
    _clip(tmp_path, "2026-12-08", "10-00-00")
    _clip(tmp_path, "2026-12-09", "11-00-00")
    _clip(tmp_path, "2026-12-09", "12-30-00")
    assert storage.list_days(tmp_path) == [("2026-12-09", 2), ("2026-12-08", 1)]
    clips = storage.list_clips(tmp_path, "2026-12-09")
    assert [c.stem for c in clips] == ["12-30-00", "11-00-00"]
    assert clips[0].duration == 12.0
    assert storage.delete_clip(tmp_path, "2026-12-08", "10-00-00")
    assert not (tmp_path / "2026-12-08").exists()


def test_path_traversal_is_rejected(tmp_path):
    assert storage.list_clips(tmp_path, "../etc") == []
    assert not storage.delete_clip(tmp_path, "2026-12-09", "../../x")


def test_cleanup_by_age_and_size(tmp_path):
    _clip(tmp_path, "2026-11-01", "10-00-00")
    _clip(tmp_path, "2026-12-08", "10-00-00", size=1000)
    _clip(tmp_path, "2026-12-09", "10-00-00", size=1000)
    removed = storage.cleanup(tmp_path, retention_days=14, max_disk_gb=1500 / 1024**3,
                              today=date(2026, 12, 9))
    assert removed == 2
    assert storage.list_days(tmp_path) == [("2026-12-09", 1)]
