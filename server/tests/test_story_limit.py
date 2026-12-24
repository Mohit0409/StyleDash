"""Stories: the 100 limit, paging with a stable cursor, summary, posters and cleanup (ProductStoryStore)."""
from __future__ import annotations

import base64
import hashlib
import json
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts import product_stories as ps  # noqa: E402
from scripts.product_stories import ProductStoryStore, StoryError  # noqa: E402


def mp4(seed: int) -> dict:
    content = b"\x00\x00\x00\x18ftypmp42" + seed.to_bytes(4, "big") + b"\x00" * 40
    return {"fileName": f"s{seed}.mp4", "contentType": "video/mp4", "dataBase64": base64.b64encode(content).decode("ascii")}


def webp(extra: bytes = b"") -> str:
    return base64.b64encode(b"RIFF\x24\x00\x00\x00WEBPVP8 " + b"\x00" * 24 + extra).decode("ascii")


class StoryTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self._folder = tempfile.TemporaryDirectory()
        self.addCleanup(self._folder.cleanup)
        self.root = Path(self._folder.name)
        self.store = ProductStoryStore(self.root)

    def add_video(self, seed: int, product_id: str = "", caption: str = "") -> dict:
        url = self.store.store_video(mp4(seed))
        return self.store.add(product_id, "video", url, caption, "admin-1")

    def add_many(self, count: int, start: int = 0) -> list[dict]:
        return [self.add_video(start + number) for number in range(count)]

    def all_ids_newest_first(self) -> list[str]:
        return [story["id"] for story in sorted(self.store.admin_list(), key=ps._sort_key, reverse=True)]


class TheLimit(StoryTestCase):
    def test_the_limit_is_one_setting_of_100(self):
        self.assertEqual(ps.MAX_UNIVERSAL_STORIES, 100)
        self.assertEqual(self.store.admin_page()["limit"], 100)
        source = (ROOT / "scripts" / "product_stories.py").read_text(encoding="utf-8")
        self.assertNotIn("MAX_UNIVERSAL_STORIES = 30", source)

    def test_one_hundred_are_accepted_and_the_101st_is_refused_with_a_clear_message(self):
        self.add_many(100)
        self.assertEqual(self.store.admin_page()["universalCount"], 100)
        with self.assertRaises(StoryError) as refused:
            self.store.precheck("", "")
        self.assertEqual((refused.exception.status, refused.exception.code), (409, "story_limit_reached"))
        self.assertIn("100", refused.exception.message)
        self.assertIn("Remove one first", refused.exception.message)
        url = self.store.store_video(mp4(1000))
        with self.assertRaises(StoryError) as refused:
            self.store.add("", "video", url, "", "admin-1")
        self.assertEqual(refused.exception.code, "story_limit_reached")
        self.assertEqual(len(self.store.admin_list()), 100)

    def test_the_30_existing_stories_keep_their_order_when_more_are_added(self):
        first = self.add_many(30)
        before = self.all_ids_newest_first()
        self.assertEqual(before, [story["id"] for story in reversed(first)])
        self.add_many(70, start=100)
        after = self.all_ids_newest_first()
        self.assertEqual(after[-30:], before)  # the old ones are the oldest 30, in the same order

    def test_two_uploads_at_the_same_time_cannot_go_over_the_limit(self):
        self.add_many(90)
        outcomes: list[str] = []
        gate = threading.Barrier(25)

        def upload(seed: int) -> None:
            url = self.store.store_video(mp4(seed))
            gate.wait()
            try:
                self.store.add("", "video", url, "", "admin-1")
                outcomes.append("ok")
            except StoryError as error:
                outcomes.append(error.code)

        threads = [threading.Thread(target=upload, args=(500 + number,)) for number in range(25)]
        for thread in threads:
            thread.start()
        for thread in threads:
            thread.join()
        self.assertEqual(outcomes.count("ok"), 10)
        self.assertEqual(outcomes.count("story_limit_reached"), 15)
        self.assertEqual(len(json.loads(self.store.path.read_text(encoding="utf-8"))["stories"]), 100)

    def test_a_video_left_by_a_refused_upload_can_be_removed_but_a_used_one_is_kept(self):
        self.add_many(100)
        orphan = self.store.store_video(mp4(900))
        used = self.store.admin_list()[0]["url"]
        self.store.discard_unused_video(orphan)
        self.store.discard_unused_video(used)
        self.assertIsNone(self.store.media_file(orphan))
        self.assertIsNotNone(self.store.media_file(used))

    def test_per_product_limit_is_unchanged(self):
        for number in range(10):
            self.add_video(number, product_id="prod-1")
        with self.assertRaises(StoryError) as refused:
            self.store.precheck("prod-1", "")
        self.assertIn("10", refused.exception.message)


class Paging(StoryTestCase):
    def test_pages_of_15_newest_first_cover_all_100_with_no_duplicates_or_gaps(self):
        self.add_many(100)
        expected = self.all_ids_newest_first()
        seen: list[str] = []
        cursor = None
        sizes = []
        while True:
            page = self.store.public_page(15, cursor)
            sizes.append(len(page["stories"]))
            seen.extend(story["id"] for story in page["stories"])
            self.assertEqual(page["total"], 100)
            cursor = page["nextCursor"]
            if cursor is None:
                break
        self.assertEqual(sizes, [15] * 6 + [10])
        self.assertEqual(seen, expected)
        self.assertEqual(len(set(seen)), 100)

    def test_stories_with_the_same_time_are_paged_without_loss(self):
        self.add_many(40)
        raw = json.loads(self.store.path.read_text(encoding="utf-8"))
        for story in raw["stories"]:
            story["createdAt"] = "2026-12-01T10:00:00+00:00"  # every story created in the same instant
        self.store.path.write_text(json.dumps(raw), encoding="utf-8")
        self.store._cache_key = None
        seen, cursor = [], None
        while True:
            page = self.store.public_page(7, cursor)
            seen.extend(story["id"] for story in page["stories"])
            cursor = page["nextCursor"]
            if cursor is None:
                break
        self.assertEqual(sorted(seen), sorted(story["id"] for story in raw["stories"]))
        self.assertEqual(len(seen), len(set(seen)))

    def test_adding_and_removing_while_paging_never_repeats_or_skips_the_rest(self):
        self.add_many(50)
        order = self.all_ids_newest_first()
        first = self.store.public_page(15, None)
        cursor = first["nextCursor"]
        # a new story arrives and an older, not yet seen one is removed while the customer watches page 1
        self.add_video(7000)
        removed = order[30]
        self.store.remove(removed)
        seen = [story["id"] for story in first["stories"]]
        while cursor:
            page = self.store.public_page(15, cursor)
            seen.extend(story["id"] for story in page["stories"])
            cursor = page["nextCursor"]
        self.assertEqual(len(seen), len(set(seen)))
        self.assertNotIn(removed, seen)
        self.assertEqual(seen, [story_id for story_id in order if story_id != removed])

    def test_bad_cursors_are_refused(self):
        self.add_many(3)
        for bad in ("x", "!!!!!!!!!!", "A" * 400, base64.urlsafe_b64encode(b"no separator here").decode(),
                    base64.urlsafe_b64encode(b"2026|not-a-story-id").decode()):
            with self.assertRaises(StoryError, msg=bad) as refused:
                self.store.public_page(15, bad)
            self.assertEqual(refused.exception.code, "invalid_story_cursor")

    def test_page_size_is_clamped(self):
        self.add_many(40)
        self.assertEqual(len(self.store.public_page(None, None)["stories"]), ps.STORY_PAGE_DEFAULT)
        self.assertEqual(len(self.store.public_page("abc", None)["stories"]), ps.STORY_PAGE_DEFAULT)
        self.assertEqual(len(self.store.public_page(1000, None)["stories"]), ps.STORY_PAGE_MAX)
        self.assertEqual(len(self.store.public_page(0, None)["stories"]), 1)

    def test_a_page_carries_no_product_id_and_no_admin_fields(self):
        self.add_video(1, caption="Hello")
        item = self.store.public_page(15, None)["stories"][0]
        self.assertEqual(set(item), {"id", "kind", "url", "caption"})

    def test_product_stories_show_only_while_the_product_is_live(self):
        self.add_video(1, product_id="prod-1")
        self.add_video(2)
        self.assertEqual(self.store.public_page(15, None)["total"], 1)
        self.assertEqual(self.store.public_page(15, None, {"prod-1"})["total"], 2)
        self.assertEqual(self.store.summary()["count"], 1)
        self.assertEqual(self.store.summary({"prod-1"})["count"], 2)

    def test_summary_is_tiny_and_changes_with_the_newest_story(self):
        self.assertEqual(self.store.summary()["count"], 0)
        self.add_video(1)
        first = self.store.summary()
        self.add_video(2)
        second = self.store.summary()
        self.assertEqual((first["count"], second["count"]), (1, 2))
        self.assertNotEqual(first["version"], second["version"])
        self.assertEqual(set(second), {"count", "version"})
        self.assertLess(len(json.dumps(second)), 80)


class Posters(StoryTestCase):
    def test_poster_is_added_beside_an_existing_video_without_touching_it_or_the_index(self):
        story = self.add_video(1)
        video_file = self.store.media_directory / Path(story["url"]).name
        video_hash = hashlib.sha256(video_file.read_bytes()).hexdigest()
        index_hash = hashlib.sha256(self.store.path.read_bytes()).hexdigest()
        self.assertEqual(self.store.missing_posters(), [{"id": story["id"], "url": story["url"]}])
        self.assertTrue(self.store.set_poster(story["url"], webp()))
        self.assertFalse(self.store.set_poster(story["url"], webp(b"other")))  # run again: nothing changes
        self.assertEqual(hashlib.sha256(video_file.read_bytes()).hexdigest(), video_hash)
        self.assertEqual(hashlib.sha256(self.store.path.read_bytes()).hexdigest(), index_hash)
        self.assertEqual(self.store.missing_posters(), [])
        item = self.store.public_page(15, None)["stories"][0]
        self.assertTrue(item["poster"].endswith(".poster.webp"))
        file, content_type = self.store.media_file(item["poster"])
        self.assertEqual(content_type, "image/webp")
        self.assertTrue(file.is_file())

    def test_bad_posters_are_refused(self):
        story = self.add_video(1)
        for bad, code in ((base64.b64encode(b"not an image at all, but long enough to pass").decode(), "invalid_story_poster"),
                          ("", "invalid_story_poster"), ("***", "invalid_story_poster"),
                          (webp(b"\x00" * (ps.STORY_POSTER_MAX_BYTES + 10)), "invalid_story_poster")):
            with self.assertRaises(StoryError, msg=bad[:20]) as refused:
                self.store.set_poster(story["url"], bad)
            self.assertEqual(refused.exception.code, code)
        with self.assertRaises(StoryError) as refused:
            self.store.set_poster("/media/story-media/" + "0" * 32 + ".mp4", webp())
        self.assertEqual(refused.exception.status, 404)
        with self.assertRaises(StoryError):
            self.store.set_poster("/media/story-media/../../x.mp4", webp())

    def test_a_poster_sent_with_the_upload_is_kept_and_a_bad_one_never_fails_the_upload(self):
        good = dict(mp4(1), posterBase64=webp())
        bad = dict(mp4(2), posterBase64="not base64 !!")
        good_url, bad_url = self.store.store_video(good), self.store.store_video(bad)
        self.assertIsNotNone(self.store.poster_url(good_url))
        self.assertIsNone(self.store.poster_url(bad_url))

    def test_removing_the_story_removes_its_video_and_poster(self):
        story = self.add_video(1)
        self.store.set_poster(story["url"], webp())
        poster = self.store.poster_url(story["url"])
        self.store.remove(story["id"])
        self.assertIsNone(self.store.media_file(story["url"]))
        self.assertIsNone(self.store.media_file(poster))

    def test_poster_urls_cannot_escape_the_folder(self):
        self.add_video(1)
        for path in ("/media/story-media/../product-stories.json", "/media/story-media/" + "a" * 32 + ".poster.webp/..",
                     "/media/story-media/%2e%2e/x.poster.webp"):
            self.assertIsNone(self.store.media_file(path))


class AdminPage(StoryTestCase):
    def test_admin_pages_cover_everything_newest_first(self):
        self.add_many(61)
        seen, cursor = [], None
        while True:
            page = self.store.admin_page(24, cursor)
            seen.extend(story["id"] for story in page["stories"])
            self.assertEqual((page["universalCount"], page["limit"], page["total"]), (61, 100, 61))
            cursor = page["nextCursor"]
            if not cursor:
                break
        self.assertEqual(seen, self.all_ids_newest_first())


if __name__ == "__main__":
    unittest.main()
