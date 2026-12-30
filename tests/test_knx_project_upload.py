import base64
import hashlib
import importlib.util
import unittest
from pathlib import Path

spec = importlib.util.spec_from_file_location(
    "uploads",
    Path(__file__).parents[1] / "custom_components/rexlite/knx_project_upload.py",
)
m = importlib.util.module_from_spec(spec)
spec.loader.exec_module(m)


class UploadTests(unittest.TestCase):
    def setUp(self):
        self.store = m.ProjectUploads()
        self.base = dict(uploadId="a" * 32, owner="operator")

    def tearDown(self):
        self.store.close()

    def call(self, action, **kw):
        return self.store.request(dict(self.base, action=action, **kw))

    def start(self, data):
        return self.call(
            "start",
            fileName="test.knxproj",
            size=len(data),
            projectFingerprint=hashlib.sha256(data).hexdigest(),
        )

    def test_retry_owner_offset_and_integrity(self):
        data = b"PK\x03\x04abcdefgh"
        self.start(data)
        first = base64.b64encode(data[:4]).decode()
        self.call("chunk", offset=0, data=first)
        self.assertEqual(self.call("chunk", offset=0, data=first)["offset"], 4)
        with self.assertRaisesRegex(ValueError, "retry_mismatch"):
            self.call("chunk", offset=0, data=base64.b64encode(b"xxxx").decode())
        with self.assertRaisesRegex(ValueError, "offset"):
            self.call("chunk", offset=5, data=first)
        with self.assertRaisesRegex(ValueError, "not_found"):
            self.store.request(dict(self.base, action="discard", owner="different"))
        with self.assertRaisesRegex(ValueError, "incomplete"):
            self.call("seal")
        self.call("chunk", offset=4, data=base64.b64encode(data[4:]).decode())
        self.assertTrue(self.call("seal")["sealed"])
        with self.store.consume("rexlite-" + self.base["uploadId"]) as path:
            self.assertEqual(path.read_bytes(), data)
            with self.assertRaisesRegex(ValueError, "processing"):
                self.call("discard")
        self.assertFalse(path.exists())

    def test_exact_100_mib_streamed_and_oversize_rejected(self):
        block = b"PK\x03\x04" + b"x" * (m.CHUNK_BYTES - 4)
        count = m.MAX_BYTES // len(block)
        digest = hashlib.sha256()
        for _ in range(count):
            digest.update(block)
        self.call(
            "start",
            fileName="large.knxproj",
            size=m.MAX_BYTES,
            projectFingerprint=digest.hexdigest(),
        )
        encoded = base64.b64encode(block).decode()
        for index in range(count):
            self.call("chunk", offset=index * len(block), data=encoded)
        result = self.call("seal")
        self.assertEqual(result["size"], 104857600)
        self.assertEqual(result["projectFingerprint"], digest.hexdigest())
        with self.assertRaisesRegex(ValueError, "too_large"):
            self.call(
                "start",
                fileName="large.knxproj",
                size=m.MAX_BYTES + 1,
                projectFingerprint=digest.hexdigest(),
            )

    def test_senders_cut_off_upload_makes_room_for_their_next(self):
        data = b"PK\x03\x04abcdefgh"
        for letter in "ab":
            self.base["uploadId"] = letter * 32
            self.start(data)
        self.base["uploadId"] = "c" * 32
        # Still being sent: nobody is pushed out.
        with self.assertRaisesRegex(ValueError, "capacity"):
            self.start(data)
        for session in self.store.sessions.values():
            session["touched"] -= m.STALE + 1
        self.store.sessions["b" * 32]["touched"] += 1
        # Somebody else's are not theirs to push out.
        self.base["owner"] = "another"
        with self.assertRaisesRegex(ValueError, "capacity"):
            self.start(data)
        self.base["owner"] = "operator"
        # The one being deployed stays, however long that takes.
        self.store.sessions["a" * 32]["consuming"] = True
        self.store.sessions["b" * 32]["touched"] -= 2
        self.start(data)
        self.assertEqual(set(self.store.sessions), {"a" * 32, "c" * 32})

    def test_sealed_upload_is_readable_without_being_consumed(self):
        data = b"PK\x03\x04abcdefgh"
        file_id = "rexlite-" + self.base["uploadId"]
        fingerprint = hashlib.sha256(data).hexdigest()
        self.start(data)
        self.call("chunk", offset=0, data=base64.b64encode(data).decode())
        with self.assertRaisesRegex(ValueError, "not_ready"):
            self.store.open_sealed(file_id, fingerprint)
        self.call("seal")
        with self.assertRaisesRegex(ValueError, "fingerprint_mismatch"):
            self.store.open_sealed(file_id, "0" * 64)
        with self.store.open_sealed(file_id, fingerprint) as stream:
            self.assertEqual(stream.read(), data)
        with self.store.consume(file_id) as path:
            self.assertEqual(path.read_bytes(), data)
            with self.assertRaisesRegex(ValueError, "not_ready"):
                self.store.open_sealed(file_id, fingerprint)

    def test_open_sealed_handle_survives_discard(self):
        data = b"PK\x03\x04abcdefgh"
        self.start(data)
        self.call("chunk", offset=0, data=base64.b64encode(data).decode())
        self.call("seal")
        with self.store.open_sealed(
            "rexlite-" + self.base["uploadId"], hashlib.sha256(data).hexdigest()
        ) as stream:
            self.call("discard")
            self.assertEqual(stream.read(), data)

    def test_wrong_fingerprint_cannot_be_consumed(self):
        self.call("start", fileName="test.knxproj", size=4, projectFingerprint="0" * 64)
        self.call("chunk", offset=0, data="UEsDBA==")
        with self.assertRaisesRegex(ValueError, "fingerprint_mismatch"):
            self.call("seal")
        with (
            self.assertRaisesRegex(ValueError, "not_ready"),
            self.store.consume("rexlite-" + self.base["uploadId"]),
        ):
            pass


if __name__ == "__main__":
    unittest.main()
