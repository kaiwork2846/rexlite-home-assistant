"""REXLiTE NVR: it chooses how cameras are decoded, and restarts for nothing."""

from __future__ import annotations

import copy
import sys
import unittest
from pathlib import Path
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).parent))
import test_camera_backup as backup  # noqa: E402 - shares the scripted Frigate
import test_frigate_bridge as base  # noqa: E402

m = base.m
CAMERA = base.CAMERA
NEW = "vigi_c540v"


class Nvr(backup.RawFrigate):
    """The scripted Frigate as REXLiTE NVR.

    It applies saved settings without a restart, unless one is forced.
    ``warmup``: how often a new camera is seen without frames, because the NVR
    tries the GPU first.
    """

    version = "0.18.4-rexlite-0664f893"

    def __init__(self, *, warmup: int = 0, **kwargs):
        super().__init__(**kwargs)
        self.warmup = warmup
        self.applied = 0

    def request(self, method: str, url, **kwargs):
        parts = urlsplit(str(url))
        call = (parts.port, method, parts.path)
        if call == (5050, "GET", "/api/stats") and self.warmup:
            self.warmup -= 1
            running, self.running = self.running, {}
            try:
                return super().request(method, url, **kwargs)
            finally:
                self.running = running
        if (
            call == (5050, "POST", "/api/restart")
            and parse_qs(parts.query).get("force") != ["true"]
            and not self.down
        ):
            self.calls.append((method, str(url), kwargs))
            self.applied += 1
            self.running = {name: 5.0 for name in self.config["cameras"]}
            return base.Response(200, {"success": True, "restarting": False})
        return super().request(method, url, **kwargs)

    def decoding(self) -> dict:
        """What the file says about each camera's decoding."""

        return {
            name: camera["ffmpeg"].get("hwaccel_args")
            for name, camera in self.config["cameras"].items()
        }


def software(count: int) -> dict:
    """Cameras as a hub added them to an older Frigate."""

    camera = copy.deepcopy(base.EXISTING[CAMERA])
    camera["ffmpeg"]["hwaccel_args"] = []
    return {f"camera_{i}": copy.deepcopy(camera) for i in range(count)}


def managed(*names: str) -> dict:
    return {name: {"host": "192.168.2.170"} for name in names}


class VersionTests(unittest.TestCase):
    def test_only_rexlite_nvr_is_trusted_with_decoding(self):
        for version in ("0.18.4-rexlite", "0.18.4-rexlite-0664f893"):
            self.assertTrue(m.is_rexlite_nvr(version))
        # The hubs' own builds before it did not say so.
        for version in ("", "0.16.1-local", "0.17.1-416a9b7", "0.18.4-abc1234"):
            self.assertFalse(m.is_rexlite_nvr(version))


class JobTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        async def rtsp_check(uri, username, password, **kwargs):
            return {"status": 200, "codecs": ["H264"]}

        patcher = patch.object(m, "rtsp_check", rtsp_check)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.stages: list[str] = []

    async def run_job(self, bridge, start, msg: dict) -> dict:
        """The finished job; ``self.stages`` are the stages it went through."""

        stages = self.stages

        class Job(dict):
            def update(self, *args, **fields):
                if "stage" in fields:
                    stages.append(fields["stage"])
                super().update(*args, **fields)

        run = bridge._run
        bridge._run = lambda job, work: run(self.watch(bridge, Job(job)), work)
        await start({"operationId": base.OPERATION, **msg})
        await bridge.active
        return bridge.job(base.OPERATION)

    def watch(self, bridge, job):
        bridge.jobs[job["jobId"]] = job
        return job

    async def test_a_new_camera_uses_the_gpu_and_nothing_restarts(self):
        for go2rtc_down in (False, True):
            self.stages.clear()
            nvr = Nvr(go2rtc_down=go2rtc_down)
            store = base.Store({"decoding": "nvr"})
            bridge = base.bridge(nvr, store)

            job = await self.run_job(bridge, bridge.start_add, base.ADD)

            self.assertEqual(job["state"], "completed", job["error"])
            self.assertNotIn("hwaccel_args", nvr.config["cameras"][NEW]["ffmpeg"])
            self.assertEqual(len(nvr.config["cameras"][NEW]["ffmpeg"]["inputs"]), 2)
            self.assertEqual((nvr.applied, nvr.restarts), (1, 0))
            self.assertIs(job["result"]["restarted"], False)
            self.assertEqual(self.stages, ["streams", "configure", "verify"])
            self.assertEqual(store.data["decoding"], "nvr")

    async def test_an_older_frigate_still_decodes_in_software(self):
        frigate = base.Frigate()
        bridge = base.bridge(frigate)

        job = await self.run_job(bridge, bridge.start_add, base.ADD)

        self.assertEqual(job["state"], "completed", job["error"])
        self.assertEqual(frigate.config["cameras"][NEW]["ffmpeg"]["hwaccel_args"], [])
        self.assertIs(job["result"]["restarted"], True)
        self.assertEqual(self.stages, ["streams", "configure", "restart", "verify"])

    async def test_a_gpu_that_fails_has_time_to_give_up(self):
        # The NVR needs a while until it decodes the camera on the CPU.
        polls = 60
        with patch.object(m, "GPU_FALLBACK_SECONDS", 5):
            nvr = Nvr(warmup=polls)
            bridge = base.bridge(nvr)
            bridge.verify_seconds = 0.05
            job = await self.run_job(bridge, bridge.start_add, base.ADD)

        self.assertEqual(job["state"], "completed", job["error"])
        self.assertEqual(job["result"]["fps"], 5.0)
        self.assertEqual(nvr.warmup, 0)

    async def test_removing_and_recording_do_not_restart_either(self):
        nvr = Nvr()
        nvr.config["cameras"][CAMERA]["record"]["enabled"] = False
        bridge = base.bridge(nvr)

        job = await self.run_job(
            bridge, bridge.start_configure, {"camera": CAMERA, "record": True}
        )

        self.assertEqual(job["state"], "completed", job["error"])
        self.assertIs(job["result"]["restarted"], False)
        self.assertEqual(job["result"]["fps"], 5.0)
        self.assertTrue(job["result"]["settings"]["record"])

        bridge = base.bridge(nvr)
        job = await self.run_job(bridge, bridge.start_remove, {"camera": CAMERA})

        self.assertEqual(job["state"], "completed", job["error"])
        self.assertIs(job["result"]["restarted"], False)
        self.assertNotIn(CAMERA, nvr.config["cameras"])
        self.assertEqual((nvr.applied, nvr.restarts), (2, 0))
        self.assertNotIn("restart", self.stages)

    async def test_the_watchdog_makes_it_restart(self):
        # Without ``force`` it would only apply what was saved a moment ago.
        nvr = Nvr()
        nvr.running[CAMERA] = 0.0
        bridge = base.bridge(nvr)
        now = 1000.0
        bridge.clock = lambda: now

        async def port_open(host, port):
            return True

        bridge.port_open = port_open
        self.assertIsNone(await bridge.check_capture())
        now += m.STALL_SECONDS
        self.assertEqual(await bridge.check_capture(), CAMERA)
        self.assertEqual((nvr.applied, nvr.restarts), (0, 1))


class HandOverTests(unittest.IsolatedAsyncioTestCase):
    """Cameras a hub added to an older Frigate, after the NVR was updated."""

    async def hub(self, nvr, store):
        bridge = base.bridge(nvr, store)
        await bridge.api()  # the watchdog asks for the version every minute
        nvr.calls.clear()
        return bridge

    async def test_a_few_cameras_at_a_time_until_all_use_the_gpu(self):
        count = m.HAND_OVER_CAMERAS + 2
        cameras = software(count)
        names = list(cameras)
        # Written by a person: another program's camera, and a preset.
        cameras["garage"] = copy.deepcopy(cameras[names[0]])
        cameras["yard"] = copy.deepcopy(cameras[names[0]])
        cameras["yard"]["ffmpeg"]["hwaccel_args"] = "preset-vaapi"
        nvr = Nvr(cameras=cameras)
        # "gone" was taken out of the NVR by hand.
        store = base.Store({"managed": managed(*names, "yard", "gone")})
        bridge = await self.hub(nvr, store)

        first = await bridge.hand_over_decoding()

        self.assertEqual(first, names[: m.HAND_OVER_CAMERAS])
        self.assertEqual(bridge.data["decoding"], "hub")
        self.assertEqual(await bridge.hand_over_decoding(), names[-2:])
        self.assertEqual(
            nvr.decoding(),
            {**dict.fromkeys(names), "garage": [], "yard": "preset-vaapi"},
        )
        # Applied at once, all cameras of a turn together; nothing restarts.
        self.assertEqual([c["requires_restart"] for c in nvr.config_sets], [0, 0])
        self.assertNotIn("update_topic", nvr.config_sets[0])
        self.assertEqual((nvr.applied, nvr.restarts), (0, 0))
        self.assertEqual(store.data["decoding"], "nvr")
        self.assertEqual(set(store.data["managed"]), {*names, "yard", "gone"})

        # From then on an empty list is a person's choice, and nobody asks.
        nvr.config["cameras"][names[0]]["ffmpeg"]["hwaccel_args"] = []
        nvr.calls.clear()
        self.assertEqual(await bridge.hand_over_decoding(), [])
        self.assertEqual(
            await (await self.hub(nvr, store)).hand_over_decoding(),
            [],
        )
        self.assertEqual(nvr.calls, [])
        self.assertEqual(nvr.decoding()[names[0]], [])

    async def test_an_older_frigate_keeps_software_decoding(self):
        frigate = backup.RawFrigate(cameras=software(1))
        store = base.Store({"managed": managed("camera_0")})
        bridge = await self.hub(frigate, store)

        self.assertEqual(await bridge.hand_over_decoding(), [])

        self.assertEqual((frigate.calls, frigate.config_sets), ([], []))
        self.assertEqual(bridge.data["decoding"], "hub")

    async def test_back_to_an_older_frigate_and_updated_again(self):
        store = base.Store({"managed": managed("camera_0"), "decoding": "nvr"})
        old = backup.RawFrigate(cameras=software(1))  # its own settings, as before

        # Home Assistant started, and the NVR has not answered yet.
        self.assertEqual(await base.bridge(old, store).hand_over_decoding(), [])
        self.assertEqual(store.data["decoding"], "nvr")

        bridge = await self.hub(old, store)
        self.assertEqual(await bridge.hand_over_decoding(), [])
        self.assertEqual((old.calls, store.data["decoding"]), ([], "hub"))

        nvr = Nvr(cameras=old.config["cameras"])
        bridge = await self.hub(nvr, store)
        self.assertEqual(await bridge.hand_over_decoding(), ["camera_0"])
        self.assertEqual(store.data["decoding"], "nvr")

    async def test_a_hub_without_earlier_cameras_is_done_at_once(self):
        nvr = Nvr()
        store = base.Store()
        bridge = await self.hub(nvr, store)

        self.assertEqual(await bridge.hand_over_decoding(), [])

        self.assertEqual(nvr.config_sets, [])
        self.assertEqual(store.data["decoding"], "nvr")

    async def test_camera_jobs_come_first(self):
        nvr = Nvr(cameras=software(1))
        bridge = await self.hub(nvr, base.Store({"managed": managed("camera_0")}))
        bridge._busy = lambda: True
        self.assertEqual(await bridge.hand_over_decoding(), [])
        self.assertEqual(nvr.calls, [])

        # One that starts while the hub reads the NVR's settings.
        answers = iter((False, True))
        bridge._busy = lambda: next(answers)
        self.assertEqual(await bridge.hand_over_decoding(), [])
        self.assertEqual((nvr.config_sets, bridge.data["decoding"]), ([], "hub"))

        del bridge._busy
        self.assertEqual(await bridge.hand_over_decoding(), ["camera_0"])

    async def test_a_refusal_is_not_repeated_every_minute(self):
        nvr = Nvr(cameras=software(1), reject=True)
        bridge = await self.hub(nvr, base.Store({"managed": managed("camera_0")}))
        now = 1000.0
        bridge.clock = lambda: now

        with self.assertRaises(m.FrigateError):
            await bridge.hand_over_decoding()
        now += 60
        self.assertEqual(await bridge.hand_over_decoding(), [])
        self.assertEqual(len(nvr.config_sets), 1)

        nvr.reject = False
        now += m.HAND_OVER_RETRY_SECONDS
        self.assertEqual(await bridge.hand_over_decoding(), ["camera_0"])
        self.assertEqual(nvr.decoding(), {"camera_0": None})


class RestoreTests(unittest.IsolatedAsyncioTestCase):
    """A backup goes back into a Frigate that decides differently."""

    async def test_an_older_hubs_cameras_use_the_gpu(self):
        old = backup.RawFrigate(cameras=software(2))
        saved = await base.bridge(old).camera_backup()
        self.assertEqual(saved["decoding"], "hub")
        # The backups of 0.1.76 and older say nothing about it.
        for missing in (False, True):
            if missing:
                del saved["decoding"]
            nvr = Nvr(cameras={}, streams={})
            store = base.Store()
            job = await backup.restore(base.bridge(nvr, store), saved)

            self.assertEqual(job["state"], "completed", job)
            self.assertEqual(nvr.decoding(), {"camera_0": None, "camera_1": None})
            self.assertIs(job["result"]["restarted"], False)
            self.assertEqual((nvr.applied, nvr.restarts), (1, 0))
            self.assertEqual(store.data["decoding"], "nvr")

    async def test_a_persons_choice_comes_back_as_it_was(self):
        nvr = Nvr(cameras=software(1))
        saved = await base.bridge(nvr, base.Store({"decoding": "nvr"})).camera_backup()
        self.assertEqual(saved["decoding"], "nvr")

        for nvr in (Nvr(cameras={}, streams={}), Nvr(cameras=software(1))):
            job = await backup.restore(base.bridge(nvr), saved)

            self.assertEqual(job["state"], "completed", job)
            self.assertEqual(nvr.decoding(), {"camera_0": []})

    async def test_an_older_frigate_gets_software_decoding(self):
        cameras = software(2)
        del cameras["camera_0"]["ffmpeg"]["hwaccel_args"]
        cameras["camera_1"]["ffmpeg"]["hwaccel_args"] = "preset-vaapi"
        # "hub": a backup made before the hub handed its earlier cameras over.
        for decoding in ("nvr", "hub"):
            bridge = base.bridge(
                Nvr(cameras=copy.deepcopy(cameras)), base.Store({"decoding": decoding})
            )
            saved = await bridge.camera_backup()
            old = backup.RawFrigate(cameras={}, streams={})
            store = base.Store({"decoding": "nvr"})

            job = await backup.restore(base.bridge(old, store), saved)

            self.assertEqual(job["state"], "completed", job)
            self.assertEqual(
                Nvr.decoding(old), {"camera_0": [], "camera_1": "preset-vaapi"}
            )
            self.assertIs(job["result"]["restarted"], True)
            self.assertEqual(store.data["decoding"], "hub")
            # The backup itself is left as it was.
            self.assertNotIn("hwaccel_args", saved["cameras"]["camera_0"]["ffmpeg"])

    async def test_two_older_frigates_keep_a_persons_automatic_choice(self):
        cameras = software(1)
        del cameras["camera_0"]["ffmpeg"]["hwaccel_args"]
        saved = await base.bridge(backup.RawFrigate(cameras=cameras)).camera_backup()
        old = backup.RawFrigate(cameras={}, streams={})

        job = await backup.restore(base.bridge(old), saved)

        self.assertEqual(job["state"], "completed", job)
        self.assertEqual(Nvr.decoding(old), {"camera_0": None})

    async def test_a_refused_camera_uses_the_gpu_as_well(self):
        cameras = software(1)
        cameras["camera_0"]["audio_transcription"] = {"enabled": True}
        saved = await base.bridge(backup.RawFrigate(cameras=cameras)).camera_backup()
        nvr = Nvr(cameras={}, streams={}, refuse=("audio_transcription",))

        job = await backup.restore(base.bridge(nvr), saved)

        self.assertEqual(job["state"], "completed", job)
        self.assertTrue(job["result"]["trimmed"])
        self.assertEqual(nvr.decoding(), {"camera_0": None})
