import threading
from pathlib import Path

from conftest import make_file
from syncx.engine import SyncEngine, conflict_name


def setup_conn(db, tmp_path, gdrive, emp="amit"):
    src = tmp_path / "work"
    src.mkdir(exist_ok=True)
    dst = gdrive / "Shared drives" / "gloria drive ai" / "Team Members" / "Amit"
    db.select_employee(emp)
    c = db.add_connection(emp, str(src), str(dst), "gloria drive ai")
    return c, src, dst


def run(db, cid, **kw):
    return SyncEngine(db, stable_seconds=0, **kw).run_connection(cid)


def test_copies_new_files_and_keeps_structure(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    make_file(src / "a.pdf", b"A" * 3000)
    make_file(src / "Client X" / "brief v1.docx", "brief")
    make_file(src / "नया" / "फ़ाइल.txt", "unicode")
    r = run(db, c.id)
    assert r.status == "ok" and r.counts["copied"] == 3
    assert (dst / "a.pdf").read_bytes() == b"A" * 3000
    assert (dst / "Client X" / "brief v1.docx").read_text() == "brief"
    assert (dst / "नया" / "फ़ाइल.txt").exists()
    assert (src / "a.pdf").exists(), "source must never be removed"


def test_second_run_copies_nothing(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    make_file(src / "a.pdf")
    run(db, c.id)
    r = run(db, c.id)
    assert r.counts["copied"] == 0 and r.counts["already"] == 1


def test_file_moved_by_n8n_is_not_copied_again(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    make_file(src / "quote.pdf", "q1")
    run(db, c.id)
    filed = gdrive / "Shared drives" / "gloria drive ai" / "Clients"
    filed.mkdir()
    (dst / "quote.pdf").rename(filed / "quote.pdf")
    r = run(db, c.id)
    assert r.counts["copied"] == 0
    assert not (dst / "quote.pdf").exists()


def test_manual_requeue_copies_again(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    make_file(src / "quote.pdf", "q1")
    run(db, c.id)
    (dst / "quote.pdf").unlink()
    db.requeue(c.id, "quote.pdf")
    r = run(db, c.id)
    assert r.counts["copied"] == 1 and (dst / "quote.pdf").exists()


def test_same_name_same_content_in_destination_is_skipped(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    make_file(src / "x.txt", "same")
    make_file(dst / "x.txt", "same")
    r = run(db, c.id)
    assert r.counts["copied"] == 0 and r.counts["already"] == 1
    assert sorted(p.name for p in dst.iterdir()) == ["x.txt"]


def test_same_name_different_content_keeps_both(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    make_file(src / "x.txt", "mine")
    make_file(dst / "x.txt", "theirs")
    r = run(db, c.id)
    assert r.counts["conflicts"] == 1
    assert (dst / "x.txt").read_text() == "theirs"
    others = [p for p in dst.iterdir() if p.name != "x.txt"]
    assert len(others) == 1 and others[0].read_text() == "mine" and "SyncX" in others[0].name


def test_new_revision_never_overwrites(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    f = make_file(src / "plan.xlsx", "v1")
    run(db, c.id)
    make_file(f, "v2 longer")
    r = run(db, c.id)
    assert r.counts["copied"] == 1
    assert (dst / "plan.xlsx").read_text() == "v1"
    assert any(p.read_text() == "v2 longer" for p in dst.iterdir() if p.name != "plan.xlsx")


def test_new_revision_after_n8n_move_goes_to_original_name(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    f = make_file(src / "plan.xlsx", "v1")
    run(db, c.id)
    (dst / "plan.xlsx").unlink()  # filed away by n8n
    make_file(f, "v2")
    run(db, c.id)
    assert (dst / "plan.xlsx").read_text() == "v2"


def test_renamed_local_file_with_same_content_is_not_copied_twice(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    make_file(src / "a.pdf", "content")
    run(db, c.id)
    (src / "a.pdf").rename(src / "a copy.pdf")
    r = run(db, c.id)
    assert r.counts["copied"] == 0


def test_source_removed_destination_kept(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    make_file(src / "a.pdf")
    run(db, c.id)
    (src / "a.pdf").unlink()
    run(db, c.id)
    assert (dst / "a.pdf").exists()


def test_temp_and_unstable_files_are_skipped(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    make_file(src / "~$report.docx")
    make_file(src / "download.crdownload")
    make_file(src / "fresh.pdf", age=0)
    r = SyncEngine(db, stable_seconds=30).run_connection(c.id)
    assert r.counts["copied"] == 0
    assert list(dst.iterdir()) == []


def test_symlinks_are_not_followed(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    outside = tmp_path / "outside"
    make_file(outside / "secret.txt")
    (src / "link").symlink_to(outside, target_is_directory=True)
    run(db, c.id)
    assert not (dst / "link").exists()


def test_large_file_streams(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    data = bytes(range(256)) * 20000  # ~5 MB, bigger than one chunk
    make_file(src / "video.mp4", data)
    run(db, c.id)
    assert (dst / "video.mp4").read_bytes() == data
    assert not any(p.name.startswith(".syncx-") for p in dst.iterdir())


def test_drive_disconnected_does_not_create_folders(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    make_file(src / "a.pdf")
    import shutil
    shutil.rmtree(dst)
    r = run(db, c.id)
    assert r.status == "drive_disconnected"
    assert not dst.exists(), "must never create a fake folder for a missing drive"


def test_cancel_stops_safely(db, tmp_path, gdrive):
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    for i in range(5):
        make_file(src / f"{i}.txt", str(i))
    ev = threading.Event()
    ev.set()
    r = run(db, c.id, cancel=ev)
    assert r.status == "cancelled"
    assert (src / "0.txt").exists()


def test_conflict_name_keeps_extension():
    n = conflict_name(Path("a/b/report.final.pdf"))
    assert n.suffix == ".pdf" and n.parent == Path("a/b") and "SyncX" in n.name


def test_progress_moves_during_a_big_copy(db, tmp_path, gdrive, monkeypatch):
    import syncx.engine as eng
    c, src, dst = setup_conn(db, tmp_path, gdrive)
    make_file(src / "big.bin", b"x" * (40 * 1024 * 1024))
    monkeypatch.setattr(eng, "CHUNK", 64 * 1024)
    seen = []
    clock = iter(range(0, 10_000_000))
    monkeypatch.setattr(eng.time, "monotonic", lambda: next(clock))
    SyncEngine(db, on_progress=lambda p: seen.append((p.state, p.percent)), stable_seconds=0).run_connection(c.id)
    states = [s for s, _ in seen]
    assert states[0] == "scanning" and states[-1] == "completed"
    middle = {pct for s, pct in seen if s == "syncing"}
    assert len(middle) > 10, "bar should move while one large file copies"
