"""Add IP cameras to the Frigate NVR that runs next to Home Assistant.

REXLiTE hubs run Frigate in Docker beside HA (host network), so its internal
API answers on 127.0.0.1. A camera gets a go2rtc restream for its main and
sub stream (like Frigate's own camera wizard), is written with
``PUT /api/config/set`` and Frigate is restarted. A job only succeeds once
Frigate reports real frames (``camera_fps`` > 0); otherwise the camera is
taken out again so a half-added camera never lingers.

Frigate 0.16–0.17 cannot add or remove cameras live reliably:

* ``CameraConfigUpdateSubscriber`` narrows its topic to the only camera when
  Frigate started with exactly one (a fresh hub's sample camera, or a hub's
  first real one), so the object processor and the recording maintainer never
  see a live ``add``; the processor thread then dies on a ``KeyError`` and no
  recording is saved for any camera.
* The live ``remove`` stops whichever camera was loaded last
  (``frigate/camera/maintainer.py``).

So both are applied with a restart. Before a removal the camera's recording
and capture are switched off live, so Frigate drops its cached segments: a
cached segment of a camera that is no longer configured makes the recording
maintainer fail every cycle (``frigate/record/maintainer.py``), for every
other camera too.

These Frigates decode a camera's detect stream in software
(``hwaccel_args: []``). Frigate's ``auto`` picks VAAPI on Intel hubs, and on
2026-10-23 VAAPI failed on a VIGI C540V sub stream every 30–40 s (``Failed to
sync surface``); after about 300 ffmpeg restarts Frigate ran out of file
descriptors, its watchdog thread died and the camera stayed without frames
until Frigate restarted. A small detect stream at 5 fps costs little CPU.
``[]`` and not ``""``: an empty string makes ``/api/config/set`` delete the
key, back to ``auto``.

REXLiTE NVR, the hubs' own Frigate from 0.18.4 on, needs neither of the two
(``is_rexlite_nvr``: its version says ``-rexlite``):

* It decodes a camera in software by itself when the GPU fails, and the user
  chooses between the GPUs of Intel and NVIDIA. An empty ``hwaccel_args``
  would keep a camera on the CPU whatever is chosen, so the hub writes none.
  The cameras it added to an older Frigate lose theirs once the hub finds a
  REXLiTE NVR, a few every minute, because each connects its detect stream
  again (``hand_over_decoding``). ``decoding`` in the hub's storage and in
  its backups says who decides: ``hub``, or ``nvr`` from then on. An empty
  list found under ``nvr`` was written by a person, and stays.
* It applies saved settings as they are: ``POST /api/restart`` answers
  ``restarting: false``, and a job goes on without waiting (``_restart``).

Frigate 0.16 leaks file descriptors on every ffmpeg restart. A camera whose
stream drops now and then (a reboot, a network blip, an encoder change) adds
up over weeks; once the descriptors run out the camera watchdog thread dies
and the camera stays at 0 fps until Frigate restarts, while the camera itself,
go2rtc live view and ONVIF settings still work (Nick hub, 2026-11-13, after 19
days of uptime). ``check_capture`` runs every minute: a camera that is enabled,
answers on its RTSP port and has had no frames for ``STALL_SECONDS`` gets
Frigate restarted, at most once per ``RECOVERY_BACKOFF`` step, so a camera that
a restart cannot fix never restarts Frigate more than a few times a day.

Camera settings (recording, detection, retention, tracked objects) change
live through Frigate's update topics, except switching recording on: Frigate
only gives an ffmpeg process its recording output when recording was enabled
at start (``frigate/config/camera/camera.py``), so that one restarts Frigate.
A camera's display name (``friendly_name``) is read by no camera process: it
is written with ``requires_restart: 0`` and no update topic, so Frigate's API
takes the new configuration at once and ``/api/config`` shows the new name.

A camera's ``live.streams`` name its restreams by size ("2K", "1080P",
"480P", the platform's 畫質 names). Frigate's UI shows these names, and so
does the MAX'Is App: the hub's maxis-home-local-api lists them as each
stream's ``quality``. A camera's 畫質 changes its sizes (from the platform,
its own web page or its vendor app) but not these names, so the App kept
showing 1520P for a stream turned to 1080P (2026-12-02). After a 畫質
change, and whenever the platform reads a camera's settings
(``camera_info``), the hub renames the sizes it named. No camera process reads
``live.streams``, so the rename applies at once, without a restart, in one
``config/set`` whose query keys apply in order: the mapping is dropped and
written again, so the main stream stays first (Frigate's and the App's
default). When a 畫質 change reshapes the detect stream (another aspect
ratio), ``detect`` follows it, which needs a restart: a background
``configure`` job, as the platform's camera page already shows.

The platform's 歷史紀錄 plays a camera's recordings the way it shows live
video: the browser's WebRTC offer goes to go2rtc, here to a stream made for
that one playback, whose source is Frigate's own VOD of the chosen time
(``/vod/<camera>/start/<s>/end/<e>``: the recordings back to back, gaps
skipped). ffmpeg copies the video, without re-encoding, and plays it in real
time (``-re``). A playback starts at the first frame of a recording: Frigate
cuts the first recording of a VOD back to the key frame before the time asked
for, which the hub cannot see, so starting anywhere else would put the
platform's clock off by up to a key frame interval. Seeking is a new playback.
go2rtc stops a stream's ffmpeg when its last viewer leaves; the hub then
removes the stream, and allows only a few playbacks at a time.

Camera credentials are written into the Frigate configuration on this hub
(that is where Frigate needs them) and remembered in this hub's private HA
storage (``.storage/rexlite.frigate``, owner-only), keyed by the camera's MAC:
a camera the hub activated, added or removed is found, probed and added again
without typing its password. They never appear in job records, results or
error messages; only ``vigi_password`` shows one, to an admin who asks.

TP-Link VIGI / InSight cameras also get their own settings through the
vendor's OpenAPI (``vigi_openapi``): day/night, encoding, microSD status and,
on license plate models, the barrier gate, the trigger mode and the plate
records. The platform's plate list and the automatic gate live in
``lpr_gate``; plates arrive through a LAN-only webhook the camera's Alarm
Server posts to.

What only the camera's own web page can set (``vigi_web``) is done in one tap
(``vigi_setup``): OpenAPI on, and on license plate models recognition on, the
Alarm Server pointed at this hub, the gate opened by the camera itself for an
allowed plate, and the camera's allow / block list merged with the platform's.
From then on every saved list is copied to the camera in the background.
"""

from __future__ import annotations

import ast
import asyncio
import base64
import contextlib
import copy
import json
import logging
import math
import re
import secrets
import time
import uuid
from collections.abc import Callable, Iterable
from datetime import UTC, datetime
from typing import Any
from urllib.parse import quote, urlencode, urlsplit

from .camera_clock import offset_minutes
from .camera_control import (
    DEFAULT_NTP,
    DIRECTIONS,
    IR_CUT_MODES,
    CameraControl,
    _yaml,
    camera_access,
    stream_sources,
)
from .camera_probe import (
    TPLINK,
    CameraError,
    camera_host,
    camera_port,
    discover_onvif,
    fallback_streams,
    onvif_streams,
    rtsp_check,
    split_credentials,
    stream_uri,
    vendor_of,
    with_credentials,
    with_raw_credentials,
)
from .lpr_gate import PlateGate, alarm_report, normalize_plate
from .vigi_openapi import (
    DAY_NIGHT_MODES,
    DOWN,
    OPENAPI_PORT,
    VIDEO_CODES,
    VigiOpenApi,
)
from .vigi_setup import USERNAME as VIGI_USERNAME
from .vigi_setup import vigi_activate, vigi_state
from .vigi_web import VigiWeb, merge_rows, plan_sync, zone_of

_LOGGER = logging.getLogger(__name__)

DATA_KEY = "rexlite_frigate"
STORE_KEY = "rexlite.frigate"
PLATE_STORE_KEY = "rexlite.lpr"
PLATE_EVENT = "rexlite_lpr"
# The longest plate-record search the camera is asked for.
MAX_RECORD_DAYS = 31
_OPENAPI_STATES = {
    "camera_openapi_off": "off",
    "camera_auth_failed": "auth_failed",
    "camera_locked": "locked",
    "camera_unreachable": "unreachable",
}
# 2: recordings and playback (歷史紀錄); configure renames a camera.
BRIDGE_API_VERSION = 2
FRIGATE_CANDIDATES = ("http://127.0.0.1:5050", "http://127.0.0.1:5000")
GO2RTC_URL = "http://127.0.0.1:1984"
RESTREAM_URL = "rtsp://127.0.0.1:8554/{name}"
# Frigate writes this sample camera when it starts without a configuration.
PLACEHOLDER_CAMERA = "name_of_your_camera"
PLACEHOLDER_PATH = "rtsp://10.0.10.10:554/rtsp"
SUPPORTED_CODECS = ("H264", "H265")
MAX_SNAPSHOT_BYTES = 600_000
_UUID = re.compile(
    r"^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$"
)
_CAMERA = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
# Labels of Frigate's default COCO model an installer can choose to track.
TRACKABLE_OBJECTS = ("person", "car", "motorcycle", "bicycle", "dog", "cat")
MAX_RETAIN_DAYS = 365
# A camera with no frames this long while its RTSP port answers means
# Frigate's capture is stuck: restart Frigate (see the module docstring).
STALL_SECONDS = 300
CAPTURE_CHECK_SECONDS = 60
# Wait between automatic restarts, longer each time one did not help.
RECOVERY_BACKOFF = (1800, 3600, 7200, 14400, 28800)
DEFAULT_RTSP_PORT = 554
# REXLiTE NVR starts a camera three times on the GPU before it gives up on it,
# and waits up to 30 s for each: a new camera gets this much more time.
GPU_FALLBACK_SECONDS = 60
# Cameras handed over to REXLiTE NVR at a time (once a minute), and how long
# the hub waits after the NVR refused it.
HAND_OVER_CAMERAS = 5
HAND_OVER_RETRY_SECONDS = 3600
# Remembered camera passwords kept per hub (oldest go first).
MAX_CREDENTIALS = 200
# Live stream names the hub gives and may rename (see the module docstring):
# sizes, and the names of a stream whose size was unknown.
_SIZE_NAME = re.compile(r"^(?:\d{3,4}P|[248]K|主串流|子串流)$", re.IGNORECASE)
SIZE_TIERS = (
    (2160, "4K"),
    (1440, "2K"),
    (1080, "1080P"),
    (720, "720P"),
    (480, "480P"),
    (360, "360P"),
)
# Aspect ratios this close are the same shape (2688×1520 and 1920×1080).
ASPECT_TOLERANCE = 0.03
# 歷史紀錄 (see the module docstring). A recordings request covers at most two
# days (the platform asks for one); recordings this close are one period on
# its timeline, which shows at most this many alerts and detections.
MAX_RECORDINGS_SECONDS = 2 * 86400
RECORDING_GAP_SECONDS = 5
MAX_RECORDING_EVENTS = 200
# One playback plays at most an hour; the platform then starts the next one.
MAX_PLAYBACK_SECONDS = 3600
# Playbacks at once: each runs an ffmpeg that copies a recorded main stream.
MAX_PLAYBACKS = 4
# go2rtc runs in the Frigate container, where Frigate's nginx answers on 5000
# whichever port the hub publishes it on. ``#input=file`` adds ``-re``.
PLAYBACK_SOURCE = (
    "ffmpeg:http://127.0.0.1:5000/vod/{camera}/start/{start}/end/{end}"
    "/index.m3u8#input=file#video=copy"
)
_PLAYBACK = re.compile(r"^rexlite_playback_[0-9a-f]{8}_")
# Frigate's VOD leaves out recordings shorter or longer than these
# (``frigate/api/media.py``; ``MAX_SEGMENT_DURATION``).
MIN_CLIP_MS = 100
MAX_CLIP_MS = 600_000
_DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")


def _component(name: str):
    # Not a static import: REXLiTE AI must load when this integration is
    # missing or failed its setup (tests/test_manifest_dependencies.py).
    return __import__(f"homeassistant.components.{name}", fromlist=("__name__",))


class FrigateError(Exception):
    """User-facing failure; ``code`` is stable for the operation platform."""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def _now() -> str:
    return datetime.now(UTC).isoformat()


def _timeout(seconds: float) -> Any:
    try:
        import aiohttp
    except ImportError:  # unit tests use a duck-typed session
        return seconds
    factory = getattr(aiohttp, "ClientTimeout", None)
    return factory(total=seconds) if factory else seconds


def _url(base: str, path: str, params: dict[str, Any] | None = None) -> Any:
    """A URL whose query is already percent-encoded (camera URLs carry ``%``)."""

    url = base + path
    if params:
        url += "?" + urlencode(params, doseq=True, quote_via=quote, safe="")
    try:
        from yarl import URL
    except ImportError:  # unit tests compare plain strings
        return url
    return URL(url, encoded=True)


async def _send(
    session: Any,
    method: str,
    url: Any,
    *,
    json_body: Any = None,
    text_body: str | None = None,
    seconds: float = 10,
    binary: bool = False,
    service: str = "Frigate",
    headers: dict[str, str] | None = None,
) -> tuple[int, Any]:
    kwargs: dict[str, Any] = {"timeout": _timeout(seconds)}
    if text_body is not None:
        headers = {**(headers or {}), "Content-Type": "text/plain"}
        kwargs["data"] = text_body.encode()
    if headers:
        kwargs["headers"] = headers
    if json_body is not None:
        kwargs["json"] = json_body
    try:
        async with session.request(method, url, **kwargs) as response:
            status = response.status
            if binary:
                return status, await response.read()
            text = await response.text()
    except Exception as err:  # noqa: BLE001 - network errors become one code
        raise FrigateError(
            "frigate_unreachable", f"無法連線到 {service}，請確認服務已啟動"
        ) from err
    try:
        payload = json.loads(text) if text else None
    except ValueError:
        payload = text
    return status, payload


def _config_result(status: int, payload: Any) -> None:
    """Raise unless ``/api/config/set`` took the change."""

    if status == 200 and not (
        isinstance(payload, dict) and payload.get("success") is False
    ):
        return
    if status in (400, 422):
        raise FrigateError(
            "frigate_config_rejected", "Frigate 未接受這組設定，原設定已保留"
        )
    if status in (404, 405):
        raise FrigateError(
            "frigate_unsupported",
            "此 Frigate 版本不支援遠端設定，請更新至 0.14 以上",
        )
    raise FrigateError("frigate_failed", f"Frigate 設定失敗（HTTP {status}）")


class FrigateApi:
    """Frigate's internal (unauthenticated) API on this host."""

    def __init__(self, session: Any, base_url: str) -> None:
        self.session = session
        self.base_url = base_url

    async def get(
        self,
        path: str,
        *,
        seconds: float = 10,
        headers: dict | None = None,
        params: dict[str, Any] | None = None,
    ) -> Any:
        status, payload = await _send(
            self.session,
            "GET",
            _url(self.base_url, "/api" + path, params),
            seconds=seconds,
            headers=headers,
        )
        if status != 200:
            raise FrigateError("frigate_failed", f"Frigate 回應錯誤（HTTP {status}）")
        return payload

    async def version(self) -> str:
        return str(await self.get("/version", seconds=4) or "").strip()[:40]

    async def config(self, *, fresh: bool = False) -> dict:
        # Frigate's nginx caches /api/config for 5 s; a read right after a
        # write must skip that cache.
        headers = {"X-Cache-Bypass": "1"} if fresh else None
        payload = await self.get("/config", seconds=15, headers=headers)
        if not isinstance(payload, dict):
            raise FrigateError("frigate_failed", "Frigate 設定格式不正確")
        return payload

    async def raw_config(self) -> str:
        """Frigate's configuration file as written, credentials included.

        Only this hub reads it, for a camera's ONVIF access; it never leaves.
        """

        payload = await self.get("/config/raw", seconds=15)
        if not isinstance(payload, str) or not payload.strip():
            raise FrigateError("frigate_failed", "無法讀取 Frigate 設定")
        return payload

    async def stats(self) -> dict:
        payload = await self.get("/stats")
        return payload if isinstance(payload, dict) else {}

    async def config_set(
        self, config_data: dict, update_topic: str | None = None, *, live: bool = False
    ) -> None:
        """Write config; without an update topic it applies at the next restart.

        ``live`` is for keys no camera process reads (``friendly_name``): with
        ``requires_restart: 0`` Frigate (0.17.1 ``config_set``) swaps in the new
        configuration at once, so ``/api/config`` shows it without a restart.
        REXLiTE NVR also applies the change to the running cameras.
        """

        body: dict[str, Any] = {
            "requires_restart": 0 if update_topic or live else 1,
            "config_data": config_data,
        }
        if update_topic:
            body["update_topic"] = update_topic
        status, payload = await _send(
            self.session,
            "PUT",
            _url(self.base_url, "/api/config/set"),
            json_body=body,
            seconds=60,
        )
        _config_result(status, payload)

    async def config_save(self, text: str) -> None:
        """Replace Frigate's configuration file with ``text``.

        Frigate checks the whole file first and keeps the old one when it is
        rejected. ``saveonly``: the caller restarts Frigate (``restart``) the way
        every other change here does.
        """

        status, payload = await _send(
            self.session,
            "POST",
            _url(self.base_url, "/api/config/save", {"save_option": "saveonly"}),
            text_body=text,
            seconds=120,
        )
        _config_result(status, payload)

    async def set_live_streams(self, camera: str, streams: dict[str, str]) -> None:
        """Replace a camera's ``live.streams`` in one write, keeping this order.

        ``config_data`` only adds and changes keys, so a renamed stream would
        move behind the others. The query form applies its keys in order: the
        mapping is dropped, then written again. No camera process reads it,
        so it applies at once (``requires_restart: 0``). Callers pass what
        ``renamed_streams`` returns: entries this form can write as they are.
        """

        prefix = f"cameras.{camera}.live.streams"
        params = {prefix: ""}
        params.update({f"{prefix}.{name}": value for name, value in streams.items()})
        status, payload = await _send(
            self.session,
            "PUT",
            _url(self.base_url, "/api/config/set", params),
            json_body={"requires_restart": 0},
            seconds=60,
        )
        _config_result(status, payload)

    async def restart(self, *, force: bool = False) -> bool:
        """Put saved settings into effect; returns whether Frigate restarts.

        REXLiTE NVR applies settings saved in the last minutes instead, when
        none of them needs a restart, and ``force`` makes it restart anyway.
        An older Frigate always restarts and answers without ``restarting``.
        """

        status, payload = await _send(
            self.session,
            "POST",
            _url(self.base_url, "/api/restart", {"force": "true"} if force else None),
            # Applying the settings of many cameras is part of the request.
            seconds=60,
        )
        if status != 200:
            raise FrigateError(
                "frigate_failed", f"Frigate 無法重新啟動（HTTP {status}）"
            )
        return not (isinstance(payload, dict) and payload.get("restarting") is False)

    async def latest_jpeg(self, camera: str, height: int) -> bytes:
        status, data = await _send(
            self.session,
            "GET",
            _url(self.base_url, f"/api/{camera}/latest.jpg", {"h": height}),
            seconds=15,
            binary=True,
            headers={"X-Cache-Bypass": "1"},
        )
        if status != 200 or not isinstance(data, bytes | bytearray) or not data:
            raise FrigateError("frigate_snapshot_failed", "目前無法取得攝影機畫面")
        if len(data) > MAX_SNAPSHOT_BYTES:
            raise FrigateError("frigate_snapshot_failed", "攝影機畫面過大")
        return bytes(data)

    async def ffprobe(self, url: str) -> dict:
        """Width, height and codec of a stream as Frigate's ffprobe sees it."""

        status, payload = await _send(
            self.session,
            "GET",
            _url(self.base_url, "/api/ffprobe", {"paths": url}),
            seconds=15,
        )
        if status != 200 or not isinstance(payload, list) or not payload:
            return {}
        first = payload[0] if isinstance(payload[0], dict) else {}
        stdout = first.get("stdout")
        streams = stdout.get("streams") if isinstance(stdout, dict) else None
        for stream in streams or []:
            if not isinstance(stream, dict) or not stream.get("width"):
                continue
            name = str(stream.get("codec_name") or stream.get("codec_long_name") or "")
            return {
                "width": _int(stream.get("width")),
                "height": _int(stream.get("height")),
                "codec": _codec_name(name),
            }
        return {}


class Go2rtcApi:
    """go2rtc inside the Frigate container, for restreams without a restart."""

    def __init__(self, session: Any, base_url: str = GO2RTC_URL) -> None:
        self.session = session
        self.base_url = base_url

    async def streams(self) -> dict:
        status, payload = await _send(
            self.session,
            "GET",
            _url(self.base_url, "/api/streams"),
            seconds=5,
            service="go2rtc",
        )
        if status != 200 or not isinstance(payload, dict):
            raise FrigateError("frigate_unreachable", "無法連線到 go2rtc")
        return payload

    async def add(self, name: str, source: str) -> None:
        # go2rtc creates the stream before it persists its own config file, so
        # a failed write (400) still leaves a live stream; check the list.
        await _send(
            self.session,
            "PUT",
            _url(self.base_url, "/api/streams", {"name": name, "src": source}),
            seconds=10,
            service="go2rtc",
        )
        if name not in await self.streams():
            raise FrigateError("frigate_restream_failed", "go2rtc 無法建立串流")

    async def stream(self, name: str) -> dict:
        """One stream's producers and consumers, as go2rtc holds them now.

        A producer lists its ``medias`` only while it is connected, that is
        while a consumer such as a browser call keeps it open. This only reads
        go2rtc's state: it never opens a connection to the camera.
        """

        status, payload = await _send(
            self.session,
            "GET",
            _url(self.base_url, "/api/streams", {"src": name}),
            seconds=5,
            service="go2rtc",
        )
        if status != 200 or not isinstance(payload, dict):
            raise FrigateError("frigate_live_failed", "攝影機即時畫面連線失敗")
        return payload

    async def webrtc(self, name: str, offer: str) -> str:
        """go2rtc's SDP answer for a browser offer (non-trickle, candidates inline)."""

        status, payload = await _send(
            self.session,
            "POST",
            _url(self.base_url, "/api/webrtc", {"src": name}),
            json_body={"type": "offer", "sdp": offer},
            seconds=20,
            service="go2rtc",
        )
        answer = payload.get("sdp") if isinstance(payload, dict) else None
        if status != 200 or not isinstance(answer, str) or not answer.startswith("v=0"):
            raise FrigateError("frigate_live_failed", "攝影機即時畫面連線失敗")
        return answer

    async def remove(self, name: str) -> None:
        with contextlib.suppress(FrigateError):
            await _send(
                self.session,
                "DELETE",
                _url(self.base_url, "/api/streams", {"src": name}),
                seconds=10,
                service="go2rtc",
            )


def _int(value: Any) -> int | None:
    try:
        return int(float(value))
    except (TypeError, ValueError):
        return None


def _codec_name(value: str) -> str:
    text = value.upper()
    if "265" in text or "HEVC" in text:
        return "H265"
    if "264" in text or "AVC" in text:
        return "H264"
    if "JPEG" in text:
        return "MJPEG"
    return text[:16]


def _host_of(value: Any) -> str:
    """The camera host behind a stream source, ignoring local restreams."""

    for item in value if isinstance(value, list) else [value]:
        with contextlib.suppress(ValueError):
            host = urlsplit(str(item or "")).hostname or ""
            if host and host not in ("127.0.0.1", "localhost"):
                return host
    return ""


def camera_hosts(name: str, camera: dict, streams: dict) -> set[str]:
    """Every camera address a Frigate camera reads from."""

    hosts: set[str] = set()
    onvif = camera.get("onvif") if isinstance(camera.get("onvif"), dict) else {}
    if onvif.get("host"):
        hosts.add(str(onvif["host"]))
    ffmpeg = camera.get("ffmpeg") if isinstance(camera.get("ffmpeg"), dict) else {}
    for item in ffmpeg.get("inputs") or []:
        path = str(item.get("path") or "") if isinstance(item, dict) else ""
        direct = _host_of(path)
        if direct:
            hosts.add(direct)
            continue
        with contextlib.suppress(ValueError):
            restream = urlsplit(path).path.strip("/")
            if restream in streams:
                hosts.add(_host_of(streams[restream]))
    live = camera.get("live") if isinstance(camera.get("live"), dict) else {}
    for restream in [name, *(live.get("streams") or {}).values()]:
        if restream in streams:
            hosts.add(_host_of(streams[restream]))
    hosts.discard("")
    return hosts


def camera_endpoints(name: str, camera: dict, streams: dict) -> set[tuple[str, int]]:
    """Each camera ``(host, RTSP port)`` a Frigate camera reads from."""

    sources: list[Any] = []
    ffmpeg = camera.get("ffmpeg") if isinstance(camera.get("ffmpeg"), dict) else {}
    for item in ffmpeg.get("inputs") or []:
        path = str(item.get("path") or "") if isinstance(item, dict) else ""
        sources.append(path)
        with contextlib.suppress(ValueError):
            restream = urlsplit(path).path.strip("/")
            if _host_of(path) == "" and restream in streams:
                sources.append(streams[restream])
    if name in streams:
        sources.append(streams[name])
    endpoints: set[tuple[str, int]] = set()
    for source in sources:
        for item in source if isinstance(source, list) else [source]:
            with contextlib.suppress(ValueError):
                parts = urlsplit(str(item or "").split("#", 1)[0])
                host = parts.hostname or ""
                if parts.scheme.startswith("rtsp") and host not in (
                    "",
                    "127.0.0.1",
                    "localhost",
                ):
                    endpoints.add((host, parts.port or DEFAULT_RTSP_PORT))
    return endpoints


async def _port_open(host: str, port: int, seconds: float = 3) -> bool:
    try:
        _reader, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), seconds
        )
    except (OSError, TimeoutError):
        return False
    writer.close()
    with contextlib.suppress(OSError):
        await writer.wait_closed()
    return True


def is_rexlite_nvr(version: str) -> bool:
    """Whether this Frigate is REXLiTE NVR (see the module docstring)."""

    return "-rexlite" in version


def is_placeholder(name: str, camera: dict) -> bool:
    if name != PLACEHOLDER_CAMERA:
        return False
    ffmpeg = camera.get("ffmpeg")
    inputs = ffmpeg.get("inputs") if isinstance(ffmpeg, dict) else None
    paths = {
        str(i.get("path"))
        for i in (inputs if isinstance(inputs, list) else [])
        if isinstance(i, dict)
    }
    return paths == {PLACEHOLDER_PATH}


def camera_key(label: str, host: str, taken: Iterable[str]) -> str:
    """A Frigate camera name (``[A-Za-z0-9_-]``) for a display label."""

    used = set(taken)
    slug = re.sub(r"[^a-z0-9]+", "_", label.lower()).strip("_")[:40]
    base = slug if len(slug) >= 3 else f"camera_{host.rsplit('.', 1)[-1]}"
    key, index = base, 2
    while key in used or f"{key}_sub" in used:
        key = f"{base}_{index}"
        index += 1
    return key


def camera_config(
    *,
    label: str,
    key: str,
    main: dict,
    sub: dict | None,
    restream: bool,
    record: bool,
    detect: bool,
    onvif: dict | None,
    software_decode: bool,
) -> dict:
    """The ``cameras.<key>`` block, shaped like Frigate's own camera wizard."""

    detect_stream = sub or main
    if restream:
        inputs = [
            {
                "path": RESTREAM_URL.format(name=key),
                "input_args": "preset-rtsp-restream",
                "roles": ["record"] if sub else ["record", "detect"],
            }
        ]
        if sub:
            inputs.append(
                {
                    "path": RESTREAM_URL.format(name=f"{key}_sub"),
                    "input_args": "preset-rtsp-restream",
                    "roles": ["detect"],
                }
            )
    else:
        inputs = [
            {
                "path": main["direct"],
                "roles": ["record"] if sub else ["record", "detect"],
            }
        ]
        if sub:
            inputs.append({"path": sub["direct"], "roles": ["detect"]})
    config: dict[str, Any] = {
        "enabled": True,
        "friendly_name": label,
        "ffmpeg": {"inputs": inputs},
        "detect": {"enabled": detect, "fps": 5},
        "record": {"enabled": record},
    }
    if software_decode:
        config["ffmpeg"]["hwaccel_args"] = []  # See the module docstring.
    if detect_stream.get("width") and detect_stream.get("height"):
        config["detect"]["width"] = detect_stream["width"]
        config["detect"]["height"] = detect_stream["height"]
    if restream:
        main_name, sub_name = stream_names(main, sub)
        streams = {main_name: key}
        if sub:
            streams[sub_name] = f"{key}_sub"
        config["live"] = {"streams": streams}
    if onvif:
        config["onvif"] = onvif
    return config


# Live stream names ----------------------------------------------------------


def size_name(width: Any, height: Any) -> str:
    """ "4K", "2K", "1080P"… by the shorter side, like the platform's 畫質 tab."""

    width, height = _int(width), _int(height)
    if not width or not height:
        return ""
    short = min(width, height)
    return next((name for floor, name in SIZE_TIERS if short >= floor), f"{short}P")


def stream_names(main: dict | None, sub: dict | None) -> tuple[str, str]:
    """Live stream names of a camera's main and sub stream.

    A stream of unknown size is 主串流 / 子串流, and so is a sub stream in the
    main stream's size tier: two streams never share a name.
    """

    main_name = size_name((main or {}).get("width"), (main or {}).get("height"))
    sub_name = size_name((sub or {}).get("width"), (sub or {}).get("height"))
    main_name = main_name or "主串流"
    if not sub_name or sub_name == main_name:
        sub_name = "子串流"
    return main_name, sub_name


def _stream_key(uri: str) -> tuple[str, frozenset[str]]:
    """Path and query parameters of an RTSP address, case folded."""

    parts = urlsplit(str(uri or "").split("#", 1)[0])
    query = frozenset(item.lower() for item in parts.query.split("&") if item)
    return parts.path.rstrip("/").lower(), query


def match_restreams(
    quality: list[dict], uris: dict[str, str], sources: dict[str, str]
) -> dict[str, dict]:
    """The ONVIF stream (``CameraControl.quality``) each restream plays.

    ``sources`` are the camera's ``main`` / ``sub`` restream sources. A
    restream plays the profile with the same RTSP path whose address has the
    restream's query (ONVIF may add its own, such as ``unicast=true``).
    Without addresses (``uris`` empty) the first profile is the main stream
    and the second the sub stream, as cameras list them. A restream without
    exactly one match is left out.
    """

    found: dict[str, dict] = {}
    for index, key in enumerate(("main", "sub")):
        if key not in sources:
            continue
        if uris:
            path, query = _stream_key(sources[key])
            matches = []
            for stream in quality:
                uri = uris.get(stream.get("profile") or "")
                if uri:
                    other_path, other_query = _stream_key(uri)
                    if other_path == path and query <= other_query:
                        matches.append(stream)
        else:
            matches = quality[index : index + 1]
        if len(matches) == 1:
            found[key] = matches[0]
    return found


def _key_safe(segment: str) -> bool:
    """``config/set`` splits keys on dots and reads a number as a list index."""

    if not segment or "." in segment:
        return False
    try:
        int(segment)
    except ValueError:
        return True
    return False


def _value_safe(value: str) -> bool:
    """``config/set``'s query form runs ``ast.literal_eval`` on comma-free values."""

    if not value or "," in value:
        return bool(value)
    try:
        ast.literal_eval(value)
    except (ValueError, SyntaxError):
        return True  # Frigate keeps it as the string it is
    except Exception:  # noqa: BLE001 - Frigate would fail on it too
        return False
    return False


def renamed_streams(
    streams: dict, camera: str, matched: dict[str, dict]
) -> dict[str, str] | None:
    """``live.streams`` named after the camera's current sizes, or None.

    Only the camera's own restreams, under a name the hub gives
    (``_SIZE_NAME``) and with a known size, are renamed; other entries and the
    order stay. None when nothing changes, two entries would share a name, or
    ``FrigateApi.set_live_streams`` could not write an entry as it is.
    """

    sized = {
        key: stream
        for key, stream in matched.items()
        if _int(stream.get("width")) and _int(stream.get("height"))
    }
    main_name, sub_name = stream_names(sized.get("main"), sized.get("sub"))
    wanted = {}
    if "main" in sized:
        wanted[camera] = main_name
    if "sub" in sized:
        wanted[f"{camera}_sub"] = sub_name
    renamed = [
        (
            wanted[value]
            if value in wanted and isinstance(name, str) and _SIZE_NAME.match(name)
            else name,
            value,
        )
        for name, value in streams.items()
    ]
    names = [name for name, _value in renamed]
    if not wanted or renamed == list(streams.items()) or len(set(names)) != len(names):
        return None
    if not _key_safe(camera) or not all(
        isinstance(name, str)
        and isinstance(value, str)
        and _key_safe(name)
        and _value_safe(value)
        for name, value in renamed
    ):
        return None
    return dict(renamed)


def _detect_restream(current: dict, camera: str) -> str | None:
    """``main`` / ``sub``: the restream Frigate decodes for detection."""

    ffmpeg = current.get("ffmpeg") if isinstance(current.get("ffmpeg"), dict) else {}
    for item in ffmpeg.get("inputs") or []:
        if isinstance(item, dict) and "detect" in (item.get("roles") or []):
            path = str(item.get("path") or "")
            for key, name in (("main", camera), ("sub", f"{camera}_sub")):
                if path == RESTREAM_URL.format(name=name):
                    return key
            return None
    return None


def detect_resize(
    current: dict,
    camera: str,
    matched: dict[str, dict],
    profile: str,
    before: tuple[Any, Any],
) -> tuple[int, int] | None:
    """The new ``detect`` size once a 畫質 change reshaped the detect stream.

    Frigate scales detect frames to ``detect.width`` × ``detect.height``; the
    hub set them to the detect stream's size when it added the camera. After
    the stream turns to another aspect ratio, snapshots and detection would be
    squeezed. A size someone chose (not the stream's old size) stays, and so
    does one for a stream that only grew or shrank (scaled, not squeezed).
    """

    detect = current.get("detect") if isinstance(current.get("detect"), dict) else {}
    configured = (_int(detect.get("width")), _int(detect.get("height")))
    old = (_int(before[0]), _int(before[1]))
    stream = matched.get(_detect_restream(current, camera) or "")
    if not stream or stream.get("profile") != profile:
        return None
    new = (_int(stream.get("width")), _int(stream.get("height")))
    if not all((*configured, *old, *new)) or configured != old or new == old:
        return None
    ratio, was = new[0] / new[1], old[0] / old[1]
    if abs(ratio - was) <= ASPECT_TOLERANCE * was:
        return None
    return new


def _public_job(job: dict) -> dict:
    return {
        key: job.get(key)
        for key in (
            "jobId",
            "kind",
            "state",
            "stage",
            "message",
            "camera",
            "label",
            "host",
            "startedAt",
            "finishedAt",
            "result",
            "error",
        )
    }


def _float(value: Any) -> float | None:
    try:
        number = float(value)
    except (TypeError, ValueError):
        return None
    return number if math.isfinite(number) else None


def _camera_arg(msg: dict) -> str:
    camera = str(msg.get("camera") or "")
    if not _CAMERA.match(camera):
        raise FrigateError("frigate_invalid_request", "攝影機名稱不正確")
    return camera


def _window(msg: dict, longest: int) -> tuple[int, int]:
    """A request's ``start`` and ``end`` (epoch seconds), ``longest`` apart at most."""

    start, end = _int(msg.get("start")), _int(msg.get("end"))
    if end is None and start is not None:
        end = start + longest
    if start is None or end is None or start < 0 or end <= start:
        raise FrigateError("frigate_invalid_request", "時間範圍不正確")
    return start, min(end, start + longest)


def recording_segments(payload: Any) -> list[tuple[float, float, float]]:
    """``(start, end, duration)`` of Frigate's recordings list, oldest first."""

    rows = []
    for item in payload if isinstance(payload, list) else []:
        if not isinstance(item, dict):
            continue
        start, end = _float(item.get("start_time")), _float(item.get("end_time"))
        if start is None or end is None or end <= start:
            continue
        duration = _float(item.get("duration"))
        if not duration or duration <= 0:
            duration = end - start
        rows.append((start, end, duration))
    rows.sort()
    return rows


def _video_times(
    segments: list[tuple[float, float, float]],
) -> list[tuple[float, float]]:
    """When each recording's video begins and ends.

    Frigate's times, except for a recording that overlaps the next one: its
    video does not hold that stretch twice. After Frigate starts or a camera
    reconnects, the first recording also holds frames buffered before its
    start time, so its video ends where the next one begins (2026-12-04: a
    recording at 19:14:41–51, the next at 19:14:49, and the first one's
    picture clock read 19:14:39).
    """

    times = []
    for index, (start, end, _duration) in enumerate(segments):
        if index + 1 < len(segments) and end - segments[index + 1][0] > 0.5:
            shift = end - segments[index + 1][0]
            start, end = start - shift, end - shift
        times.append((start, end))
    return times


def recording_periods(
    segments: list[tuple[float, float, float]], start: float, end: float
) -> list[dict]:
    """The recorded stretches between ``start`` and ``end``, for a timeline."""

    periods: list[list[float]] = []
    for seg_start, seg_end in _video_times(segments):
        seg_start, seg_end = max(seg_start, start), min(seg_end, end)
        if seg_end <= seg_start:
            continue
        if periods and seg_start <= periods[-1][1] + RECORDING_GAP_SECONDS:
            periods[-1][1] = max(periods[-1][1], seg_end)
        else:
            periods.append([seg_start, seg_end])
    return [{"start": math.floor(s), "end": math.ceil(e)} for s, e in periods]


def playback_start(
    segments: list[tuple[float, float, float]], wanted: float
) -> float | None:
    """Where a playback from ``wanted`` begins: the start of a recording.

    The recording that holds ``wanted`` (or the next one), moved back past
    any recording that overlaps its start, so Frigate's VOD cuts none of them
    (see the module docstring).
    """

    holding = [s for s, e, _d in segments if s <= wanted < e]
    later = [s for s, _e, _d in segments if s > wanted]
    begin = min(holding) if holding else min(later, default=None)
    while begin is not None:
        earlier = [s for s, e, _d in segments if s < begin < e]
        if not earlier:
            return begin
        begin = min(earlier)
    return None


def playback_timeline(
    segments: list[tuple[float, float, float]], start: float, end: float
) -> list[dict]:
    """Where a playback's seconds fall in time, as Frigate's VOD joins them.

    ``/vod`` plays the recordings between ``start`` (a recording's start, from
    ``playback_start``) and ``end`` back to back: gaps are skipped and the
    last one is cut at ``end`` (``frigate/api/media.py``). Second ``p`` of the
    playback shows ``run["start"] + p - run["at"]`` of the run it falls in,
    in the times of the recordings' video (``_video_times``).
    """

    runs: list[dict] = []
    at = 0.0
    video = _video_times(segments)
    for (seg_start, seg_end, duration), (begin, _) in zip(segments, video, strict=True):
        if seg_end <= start or seg_start > end:
            continue
        ms = int(duration * 1000)
        if seg_end > end:
            ms -= int((seg_end - end) * 1000)
        if not MIN_CLIP_MS <= ms < MAX_CLIP_MS:
            continue
        length = ms / 1000
        if runs and abs(begin - runs[-1]["end"]) < 0.5:
            runs[-1]["end"] = round(runs[-1]["end"] + length, 3)
        else:
            runs.append(
                {
                    "at": round(at, 3),
                    "start": round(begin, 3),
                    "end": round(begin + length, 3),
                }
            )
        at += length
    return runs


def review_events(payload: Any) -> list[dict]:
    """Frigate's review items (alerts and detections), oldest first."""

    events = []
    for item in payload if isinstance(payload, list) else []:
        if not isinstance(item, dict):
            continue
        begin = _float(item.get("start_time"))
        if begin is None:
            continue
        finish = _float(item.get("end_time"))
        data = item.get("data") if isinstance(item.get("data"), dict) else {}
        objects = {str(o)[:32] for o in data.get("objects") or [] if isinstance(o, str)}
        events.append(
            {
                "start": math.floor(begin),
                "end": math.ceil(finish) if finish is not None else None,
                "severity": "alert" if item.get("severity") == "alert" else "detection",
                "objects": sorted(objects)[:8],
            }
        )
    events.sort(key=lambda event: event["start"])
    return events[-MAX_RECORDING_EVENTS:]


def recording_days(payload: Any) -> list[str]:
    """Days with recordings (``YYYY-MM-DD``, the hub's time zone), newest first."""

    if isinstance(payload, dict):
        days = [day for day, recorded in payload.items() if recorded]
    elif isinstance(payload, list):
        days = [item.get("day") for item in payload if isinstance(item, dict)]
    else:
        days = []
    found = {day for day in days if isinstance(day, str) and _DAY.match(day)}
    return sorted(found, reverse=True)


class FrigateBridge:
    """``rexlite/frigate/*`` logic; HA is injected so it stays testable."""

    def __init__(
        self,
        *,
        store: Any,
        session: Any,
        create_task: Callable,
        interfaces: Callable[[], Any] | None = None,
        integration_version: str = "",
        time_zone: Callable[[], str | None] | None = None,
        candidates: Iterable[str] = FRIGATE_CANDIDATES,
        go2rtc_url: str = GO2RTC_URL,
        sleep: Callable[[float], Any] = asyncio.sleep,
        verify_seconds: float = 90,
        restart_seconds: float = 180,
        drain_seconds: float = 15,
        plate_store: Any = None,
        fire_event: Callable[[dict], None] | None = None,
        http_port: Callable[[], int] | None = None,
        arp_table: Callable[[], Any] | None = None,
        clock: Callable[[], float] = time.monotonic,
        port_open: Callable[[str, int], Any] | None = None,
    ) -> None:
        self.store = store
        self.session = session
        self.create_task = create_task
        self.interfaces = interfaces
        self.integration_version = integration_version
        self.time_zone = time_zone or (lambda: None)
        self.candidates = tuple(candidates)
        self.go2rtc = Go2rtcApi(session, go2rtc_url)
        self.sleep = sleep
        self.verify_seconds = verify_seconds
        self.restart_seconds = restart_seconds
        self.drain_seconds = drain_seconds
        self.data: dict[str, Any] = {}
        self.loaded = False
        self.base_url: str | None = None
        self.version = ""
        self.jobs: dict[str, dict] = {}
        self.active: asyncio.Task | None = None
        # One ONVIF operation per camera at a time (a move ends with a stop).
        self.camera_locks: dict[str, asyncio.Lock] = {}
        # What the last camera_info said each camera can do (``panTilt``,
        # ``zoom``); a move on an axis it reported as missing is refused.
        self.ptz_axes: dict[str, dict] = {}
        # OpenAPI session tokens, per camera and password. OpenAPI requests
        # queue on their own lock, so a slow camera never holds up ONVIF.
        self.vigi_tokens: dict[str, tuple[str, float]] = {}
        self.vigi_locks: dict[str, asyncio.Lock] = {}
        # The camera's web page API: one session per camera at a time; a
        # background copy of the plate list per camera, restarted on each save.
        self.web_locks: dict[str, asyncio.Lock] = {}
        self.plate_syncs: dict[str, Any] = {}
        self.http_port = http_port or (lambda: 8123)
        self.plates = PlateGate(
            plate_store if plate_store is not None else _MemoryStore(),
            open_gate=self._open_gate,
            fire=fire_event or (lambda _event: None),
        )
        # Alarm Server packets name no camera: the sender's IP does.
        self.host_cameras: dict[str, tuple[str, str]] = {}
        self.host_cameras_at = -1e9
        # Camera IP → MAC, from discovery and the hub's ARP table.
        self.arp_table = arp_table
        self.macs: dict[str, str] = {}
        # Capture watchdog: when each camera was first seen without frames,
        # the last automatic restart and how many in a row did not help.
        self.clock = clock
        self.port_open = port_open or _port_open
        self.stalled: dict[str, float] = {}
        self.recovered_at: float | None = None
        self.recoveries = 0
        self.last_recovery: dict | None = None
        self.capture_lock = asyncio.Lock()
        # When cameras may be handed over to REXLiTE NVR (again).
        self.hand_over_after = 0.0
        # Playback streams being set up (not watched yet), and whether this HA
        # has started any since it started (the minute timer then prunes).
        self.playback_pending: set[str] = set()
        self.played = False

    # Storage ---------------------------------------------------------------

    async def load(self) -> None:
        if self.loaded:
            return
        stored = await self.store.async_load() or {}
        self.data = {
            "managed": dict(stored.get("managed") or {}),
            "jobs": list(stored.get("jobs") or [])[-10:],
            "credentials": dict(stored.get("credentials") or {}),
            # Who decides how cameras are decoded (see the module docstring).
            "decoding": "nvr" if stored.get("decoding") == "nvr" else "hub",
        }
        for job in self.data["jobs"]:
            if job.get("state") == "running":
                # HA restarted mid-job; Frigate may hold a partial camera.
                job.update(
                    state="interrupted",
                    finishedAt=job.get("finishedAt") or _now(),
                    error={
                        "code": "frigate_interrupted",
                        "message": "中樞主機重新啟動，作業已中斷，請重新檢查攝影機",
                    },
                )
        self.loaded = True

    async def _save(self) -> None:
        await self.store.async_save(self.data)

    # Frigate access --------------------------------------------------------

    async def api(self) -> FrigateApi:
        """The first Frigate URL that answers; remembered until it fails."""

        order = [self.base_url] if self.base_url else []
        order += [c for c in self.candidates if c not in order]
        for base_url in order:
            api = FrigateApi(self.session, base_url)
            with contextlib.suppress(FrigateError):
                version = await api.version()
                if version:
                    self.base_url, self.version = base_url, version
                    return api
        self.base_url = None
        raise FrigateError(
            "frigate_unreachable",
            "找不到主機上的 Frigate（:5050），請確認 Frigate 已啟動",
        )

    async def status(self) -> dict:
        await self.load()
        job = self.data["jobs"][-1] if self.data["jobs"] else None
        result: dict[str, Any] = {
            "bridgeVersion": BRIDGE_API_VERSION,
            "integrationVersion": self.integration_version,
            "frigate": {"reachable": False},
            "cameras": [],
            "job": _public_job(job) if job else None,
        }
        try:
            api = await self.api()
            config = await api.config()
            stats = await api.stats()
        except FrigateError as err:
            result["frigate"] = {
                "reachable": False,
                "error": {"code": err.code, "message": err.message},
            }
            return result
        restream = True
        try:
            await self.go2rtc.streams()
        except FrigateError:
            restream = False
        service = stats.get("service") if isinstance(stats.get("service"), dict) else {}
        result["frigate"] = {
            "reachable": True,
            "version": self.version,
            "uptime": _int(service.get("uptime")),
            "restream": restream,
        }
        if self.last_recovery:
            result["frigate"]["recovery"] = dict(self.last_recovery)
        result["cameras"] = self._cameras(config, stats)
        return result

    def _cameras(self, config: dict, stats: dict) -> list[dict]:
        cameras = (
            config.get("cameras") if isinstance(config.get("cameras"), dict) else {}
        )
        go2rtc = config.get("go2rtc") if isinstance(config.get("go2rtc"), dict) else {}
        streams = (
            go2rtc.get("streams") if isinstance(go2rtc.get("streams"), dict) else {}
        )
        live = stats.get("cameras") if isinstance(stats.get("cameras"), dict) else {}
        managed = self.data.get("managed", {})
        listed = []
        for name, camera in cameras.items():
            if not isinstance(camera, dict):
                continue
            current = live.get(name) if isinstance(live.get(name), dict) else {}
            fps = float(current.get("camera_fps") or 0)
            hosts = sorted(camera_hosts(name, camera, streams))
            listed.append(
                {
                    **camera_settings(camera),
                    "camera": name,
                    "label": str(camera.get("friendly_name") or name)[:120],
                    "host": hosts[0] if hosts else "",
                    "enabled": camera.get("enabled") is not False,
                    "ptz": bool((camera.get("onvif") or {}).get("host")),
                    "fps": round(fps, 1),
                    "detectFps": round(float(current.get("detection_fps") or 0), 1),
                    "online": fps > 0,
                    "managed": name in managed,
                    "placeholder": is_placeholder(name, camera),
                }
            )
        return sorted(listed, key=lambda c: (c["placeholder"], c["label"].lower()))

    # Capture watchdog ------------------------------------------------------

    async def check_capture(self) -> str | None:
        """Restart Frigate when a reachable camera's capture is stuck.

        Returns the camera that caused a restart. See the module docstring.
        """

        if self.capture_lock.locked():
            return None
        async with self.capture_lock:
            return await self._check_capture()

    async def _check_capture(self) -> str | None:
        if self.active is not None and not self.active.done():
            # A camera job restarts Frigate itself; start counting afresh.
            self.stalled.clear()
            return None
        try:
            api = await self.api()
            config = await api.config()
            stats = await api.stats()
        except FrigateError:
            self.stalled.clear()
            return None
        now = self.clock()
        cameras = (
            config.get("cameras") if isinstance(config.get("cameras"), dict) else {}
        )
        go2rtc = config.get("go2rtc") if isinstance(config.get("go2rtc"), dict) else {}
        streams = (
            go2rtc.get("streams") if isinstance(go2rtc.get("streams"), dict) else {}
        )
        live = stats.get("cameras") if isinstance(stats.get("cameras"), dict) else {}
        dark: dict[str, dict] = {}
        for name, camera in cameras.items():
            if (
                not isinstance(camera, dict)
                or camera.get("enabled") is False
                or is_placeholder(name, camera)
            ):
                continue
            current = live.get(name) if isinstance(live.get(name), dict) else {}
            if not float(current.get("camera_fps") or 0):
                dark[name] = camera
        self.stalled = {name: self.stalled.get(name, now) for name in dark}
        if not dark:
            self.recovered_at, self.recoveries = None, 0
            return None
        if self.recovered_at is not None:
            step = RECOVERY_BACKOFF[min(self.recoveries, len(RECOVERY_BACKOFF)) - 1]
            if now - self.recovered_at < step:
                return None
        for name, since in self.stalled.items():
            if now - since < STALL_SECONDS:
                continue
            endpoints = camera_endpoints(name, dark[name], streams)
            # A camera that is off or unplugged is really offline: a restart
            # would only interrupt the other cameras.
            if not endpoints or not any(
                [await self.port_open(host, port) for host, port in endpoints]
            ):
                continue
            try:
                await api.restart(force=True)
            except FrigateError as err:
                _LOGGER.warning("Frigate restart for %s failed: %s", name, err.message)
                return None
            _LOGGER.warning(
                "Frigate had no frames from %s for %d s while the camera answers;"
                " restarted Frigate",
                name,
                int(now - since),
            )
            self.recovered_at = now
            self.recoveries += 1
            self.stalled.clear()
            self.last_recovery = {"camera": name, "at": _now()}
            return name
        return None

    # Decoding ----------------------------------------------------------------

    async def hand_over_decoding(self) -> list[str]:
        """Let REXLiTE NVR decide how the hub's earlier cameras are decoded.

        Takes back the software decoding the hub wrote for an older Frigate,
        from a few cameras per call. Returns them. See the module docstring.
        """

        await self.load()
        if not self.version or self._busy():
            return []
        if not is_rexlite_nvr(self.version):
            # Somebody may have gone back to an older Frigate and its settings:
            # its cameras are handed over again after the next update.
            if self.data["decoding"] != "hub":
                self.data["decoding"] = "hub"
                await self._save()
            return []
        if self.data["decoding"] == "nvr" or self.clock() < self.hand_over_after:
            return []
        self.hand_over_after = self.clock() + HAND_OVER_RETRY_SECONDS
        api = await self.api()
        # As written: /api/config does not tell a camera's own setting apart.
        cameras = _section(_yaml(await api.raw_config()).get("cameras"))
        waiting = [
            name
            for name in self.data["managed"]
            if _section(_section(cameras.get(name)).get("ffmpeg")).get("hwaccel_args")
            == []
        ]
        names = waiting[:HAND_OVER_CAMERAS]
        if names and not self._busy():
            await api.config_set(
                {"cameras": {name: {"ffmpeg": {"hwaccel_args": ""}} for name in names}},
                live=True,
            )
            _LOGGER.info("REXLiTE NVR decides how to decode %s now", ", ".join(names))
            waiting = waiting[HAND_OVER_CAMERAS:]
        else:
            names = []
        if not waiting:
            self.data["decoding"] = "nvr"
            await self._save()
        self.hand_over_after = 0.0
        return names

    # Discovery and probing ---------------------------------------------------

    async def discover(self, msg: dict) -> dict:
        await self.load()
        started = time.monotonic()
        interfaces = await self._interfaces()
        try:
            cameras = await discover_onvif(
                interfaces, seconds=float(msg.get("seconds", 3))
            )
        except CameraError as err:
            raise FrigateError(err.code, err.message) from None
        configured = await self._configured_hosts()
        for camera in cameras:
            camera["configured"] = configured.get(camera["host"])
        # A factory-fresh VIGI answers discovery but no login until activated.
        fresh = [
            c for c in cameras if c.get("vendor") == TPLINK and not c["configured"]
        ]
        states = await asyncio.gather(
            *(vigi_state(self.session, c["host"], 2) for c in fresh)
        )
        for camera in cameras:
            camera["uninitialized"] = False
        for camera, state in zip(fresh, states, strict=True):
            camera["uninitialized"] = state == "uninitialized"
        table = await self._arp()
        for camera in cameras:
            mac = normalize_mac(camera.get("mac")) or table.get(camera["host"], "")
            if mac:
                self.macs[camera["host"]] = mac
                camera["mac"] = mac_label(mac)
            # A camera the hub knows the password of is added without typing it.
            camera["remembered"] = bool(
                not camera["configured"]
                and not camera["uninitialized"]
                and self._remembered(camera["host"], mac)
            )
        return {
            "cameras": cameras,
            "durationMs": int((time.monotonic() - started) * 1000),
            "scannedAt": _now(),
        }

    async def _interfaces(self) -> list[str | None]:
        if self.interfaces is None:
            return [None]
        with contextlib.suppress(Exception):
            found = self.interfaces()
            if asyncio.iscoroutine(found):
                found = await found
            addresses = [str(a) for a in found or [] if a]
            if addresses:
                return addresses
        return [None]

    async def _configured_hosts(self) -> dict[str, dict]:
        """Camera host → the Frigate camera already reading from it."""

        try:
            config = await (await self.api()).config()
        except FrigateError:
            return {}
        cameras = (
            config.get("cameras") if isinstance(config.get("cameras"), dict) else {}
        )
        go2rtc = config.get("go2rtc") if isinstance(config.get("go2rtc"), dict) else {}
        streams = (
            go2rtc.get("streams") if isinstance(go2rtc.get("streams"), dict) else {}
        )
        hosts: dict[str, dict] = {}
        for name, camera in cameras.items():
            if isinstance(camera, dict):
                for host in camera_hosts(name, camera, streams):
                    hosts.setdefault(
                        host,
                        {
                            "camera": name,
                            "label": str(camera.get("friendly_name") or name),
                        },
                    )
        return hosts

    async def probe(self, msg: dict) -> dict:
        """Find the camera's streams and prove they answer to these credentials."""

        await self.load()
        try:
            host = camera_host(msg.get("host"))
            port = camera_port(msg.get("port"), 80)
            username, password = (
                str(msg.get("username") or ""),
                str(msg.get("password") or ""),
            )
            manual = str(msg.get("rtspUrl") or "").strip()
            if manual:
                bare, url_user, url_password = split_credentials(manual)
                if url_user and not username:
                    username, password = url_user, url_password
                manual = stream_uri(bare, host)
        except CameraError as err:
            raise FrigateError(err.code, err.message) from None
        remembered = False
        if not username and not password and not manual:
            known = await self.remembered(host)
            if known:
                username, password, remembered = (
                    known["username"],
                    known["password"],
                    True,
                )
        vendor = vendor_of(msg.get("hint"))
        device: dict[str, str] = {}
        onvif: dict[str, Any] = {"ok": False}
        candidates: list[dict] = []
        try:
            if manual:
                candidates = [{"uri": manual, "name": "手動輸入"}]
            else:
                try:
                    found = await onvif_streams(
                        self.session, host, port, username, password
                    )
                except CameraError as err:
                    if err.code == "camera_auth_failed":
                        await self._raise_if_uninitialized(host)
                        raise
                    onvif["error"] = {"code": err.code, "message": err.message}
                else:
                    device = found["device"]
                    vendor = (
                        vendor_of(device.get("manufacturer"), device.get("model"))
                        or vendor
                    )
                    onvif = {"ok": True, "port": found["port"], "ptz": found["ptz"]}
                    for profile in found["profiles"]:
                        with contextlib.suppress(CameraError):
                            candidates.append(
                                {**profile, "uri": stream_uri(profile["uri"], host)}
                            )
            streams = await self._check(candidates, username, password)
            if not any(s["ok"] for s in streams) and not manual:
                streams = (
                    await self._fallback(host, vendor, username, password) or streams
                )
        except CameraError as err:
            raise FrigateError(err.code, err.message) from None
        await self._fill_dimensions(streams, username, password)
        main, sub = pick_streams(streams)
        configured = await self._configured_hosts()
        return {
            "host": host,
            "vendor": vendor,
            "device": device,
            "onvif": onvif,
            "streams": streams,
            "main": main["uri"] if main else None,
            "sub": sub["uri"] if sub else None,
            "existing": configured.get(host),
            "suggestedName": (device.get("model") or msg.get("hint") or "")[:60],
            "hints": _hints(vendor, onvif, streams),
            # Probed with the password this hub remembered; add needs none.
            "remembered": remembered,
        }

    async def _raise_if_uninitialized(self, host: str) -> None:
        if await vigi_state(self.session, host, 3) == "uninitialized":
            raise CameraError("camera_uninitialized", "攝影機尚未開通，可一鍵開通")

    async def activate(self, msg: dict) -> dict:
        """Activate a factory-fresh VIGI camera with the installer's password."""

        password = str(msg.get("password") or "")
        try:
            result = await vigi_activate(
                self.session,
                msg.get("host"),
                password,
                onvif_port=camera_port(msg.get("port"), 80),
                time_zone=self.time_zone(),
            )
        except CameraError as err:
            raise FrigateError(err.code, err.message) from None
        if result.get("zone") is False:
            # No ONVIF spelling of the zone took: write it as the page does.
            with contextlib.suppress(CameraError):
                zone = self.time_zone()
                web = VigiWeb(self.session, result["host"], password)
                await web.set_zone(zone, offset_minutes(zone))
                result["zone"] = "page"
        # The password the platform generated: remembered for every later step.
        await self.remember(result["host"], result["username"], password, "activate")
        return {**result, "remembered": True}

    async def _check(
        self, candidates: list[dict], username: str, password: str
    ) -> list[dict]:
        streams: list[dict] = []
        seen: set[str] = set()
        for candidate in candidates:
            uri = candidate["uri"]
            if uri in seen:
                continue
            seen.add(uri)
            stream = {
                "uri": uri,
                "name": str(candidate.get("name") or "")[:64],
                "codec": candidate.get("codec") or "",
                "width": candidate.get("width"),
                "height": candidate.get("height"),
                "fps": candidate.get("fps"),
                "ok": False,
                "error": None,
            }
            try:
                checked = await rtsp_check(uri, username, password)
            except CameraError as err:
                if err.code == "camera_auth_failed":
                    raise
                stream["error"] = {"code": err.code, "message": err.message}
            else:
                stream["ok"] = True
                stream["codec"] = stream["codec"] or (checked["codecs"] or [""])[0]
            streams.append(stream)
        return streams

    async def _fallback(
        self, host: str, vendor: str | None, username: str, password: str
    ) -> list[dict]:
        """Well-known RTSP paths, vendor first; stops at the first working pair."""

        paths = fallback_streams(host, vendor)
        for index in range(0, len(paths), 2):
            pair = paths[index : index + 2]
            try:
                await rtsp_check(pair[0], username, password)
            except CameraError as err:
                if err.code in ("camera_auth_failed", "camera_unreachable"):
                    raise
                continue
            names = ("主串流", "子串流")
            return await self._check(
                [{"uri": uri, "name": names[i]} for i, uri in enumerate(pair)],
                username,
                password,
            )
        return []

    async def _fill_dimensions(
        self, streams: list[dict], username: str, password: str
    ) -> None:
        """Ask Frigate's ffprobe for the size of streams ONVIF did not describe."""

        missing = [
            s for s in streams if s["ok"] and not (s.get("width") and s.get("height"))
        ]
        if not missing:
            return
        try:
            api = await self.api()
        except FrigateError:
            return
        for stream in missing:
            with contextlib.suppress(FrigateError):
                info = await api.ffprobe(
                    with_raw_credentials(stream["uri"], username, password)
                )
                stream["width"] = stream.get("width") or info.get("width")
                stream["height"] = stream.get("height") or info.get("height")
                stream["codec"] = stream.get("codec") or info.get("codec") or ""

    # Remembered credentials ---------------------------------------------------

    async def _arp(self) -> dict[str, str]:
        if self.arp_table is None:
            return {}
        with contextlib.suppress(Exception):
            table = self.arp_table()
            if hasattr(table, "__await__"):
                table = await table
            return {str(k): normalize_mac(v) for k, v in dict(table or {}).items()}
        return {}

    async def _mac(self, host: str) -> str:
        if host not in self.macs:
            mac = (await self._arp()).get(host, "")
            if mac:
                self.macs[host] = mac
        return self.macs.get(host, "")

    def _remembered(self, host: str, mac: str) -> dict | None:
        entries = self.data.get("credentials") or {}
        if mac:
            for entry in entries.values():
                if entry.get("mac") == mac:
                    return entry
        for entry in entries.values():
            # A host match only counts when no MAC says it is another camera.
            if entry.get("host") == host and not (
                mac and entry.get("mac") and entry["mac"] != mac
            ):
                return entry
        return None

    async def remembered(self, host: str) -> dict | None:
        """The password this hub remembers for the camera at ``host``."""

        await self.load()
        return self._remembered(host, await self._mac(host))

    async def remember(
        self, host: str, username: str, password: str, source: str
    ) -> None:
        if not password:
            return
        await self.load()
        mac = await self._mac(host)
        entries = {
            key: entry
            for key, entry in (self.data.get("credentials") or {}).items()
            if entry.get("host") != host and not (mac and entry.get("mac") == mac)
        }
        entries[mac or f"host:{host}"] = {
            "host": host,
            "mac": mac or None,
            "username": username or "admin",
            "password": password,
            "source": source,
            "at": _now(),
        }
        newest = sorted(entries.items(), key=lambda item: item[1]["at"])
        self.data["credentials"] = dict(newest[-MAX_CREDENTIALS:])
        await self._save()

    async def vigi_password(self, msg: dict) -> dict:
        """A camera's password for an admin who asks (to sign in on its web page)."""

        await self.load()
        camera = str(msg.get("camera") or "")
        if camera:
            if not _CAMERA.match(camera):
                raise FrigateError("frigate_invalid_request", "攝影機名稱不正確")
            access = camera_access(await (await self.api()).raw_config(), camera)
            host = access["host"]
        else:
            host, access = camera_host(msg.get("host")), None
        known = await self.remembered(host)
        if known:
            username, password = known["username"], known["password"]
            source, at = known.get("source"), known.get("at")
        elif access:
            username, password, source, at = (
                access["username"],
                access["password"],
                "frigate",
                None,
            )
        else:
            raise FrigateError(
                "camera_credentials_missing", "主機沒有記住這台攝影機的密碼"
            )
        return {
            "host": host,
            "username": username,
            "password": password,
            "source": source,
            "at": at,
        }

    # Jobs -----------------------------------------------------------------------

    def job(self, job_id: str) -> dict:
        job = self.jobs.get(job_id) or next(
            (j for j in self.data.get("jobs", []) if j.get("jobId") == job_id), None
        )
        if job is None:
            raise FrigateError(
                "frigate_job_not_found", "找不到這個攝影機作業，請重新整理"
            )
        return _public_job(job)

    async def start_add(self, msg: dict) -> dict:
        await self.load()
        if not msg.get("username") and not msg.get("password"):
            with contextlib.suppress(CameraError):
                known = await self.remembered(camera_host(msg.get("host")))
                if known:
                    msg = {
                        **msg,
                        "username": known["username"],
                        "password": known["password"],
                    }
        request = self._add_request(msg)
        return self._start(
            "add",
            msg["operationId"],
            {"label": request["label"], "host": request["host"]},
            lambda job: self._add(job, request),
        )

    async def start_remove(self, msg: dict) -> dict:
        await self.load()
        camera = str(msg.get("camera") or "")
        if not _CAMERA.match(camera):
            raise FrigateError("frigate_invalid_request", "攝影機名稱不正確")
        return self._start(
            "remove",
            msg["operationId"],
            {"camera": camera},
            lambda job: self._remove(job, camera),
        )

    async def start_configure(self, msg: dict) -> dict:
        await self.load()
        camera = str(msg.get("camera") or "")
        if not _CAMERA.match(camera):
            raise FrigateError("frigate_invalid_request", "攝影機名稱不正確")
        changes = settings_request(msg)
        return self._start(
            "configure",
            msg["operationId"],
            {"camera": camera},
            lambda job: self._configure(job, camera, changes),
        )

    def _add_request(self, msg: dict) -> dict:
        try:
            host = camera_host(msg.get("host"))
            username = str(msg.get("username") or "")
            password = str(msg.get("password") or "")
            main = stream_uri(msg.get("main"), host)
            sub = stream_uri(msg["sub"], host) if msg.get("sub") else None
            onvif_port = (
                camera_port(msg.get("onvifPort"), 80) if msg.get("ptz") else None
            )
        except CameraError as err:
            raise FrigateError(err.code, err.message) from None
        if sub == main:
            sub = None
        label = re.sub(r"\s+", " ", str(msg.get("name") or "")).strip()
        if not label or len(label) > 60 or any(ord(c) < 32 for c in label):
            raise FrigateError("frigate_invalid_request", "請輸入 1–60 字的攝影機名稱")
        return {
            "label": label,
            "host": host,
            "username": username,
            "password": password,
            "main": {
                "uri": main,
                "width": _int(msg.get("mainWidth")),
                "height": _int(msg.get("mainHeight")),
            },
            "sub": (
                {
                    "uri": sub,
                    "width": _int(msg.get("subWidth")),
                    "height": _int(msg.get("subHeight")),
                }
                if sub
                else None
            ),
            "record": msg.get("record") is not False,
            "detect": msg.get("detect") is not False,
            "onvifPort": onvif_port,
        }

    def _start(self, kind: str, operation_id: str, fields: dict, run: Callable) -> dict:
        if not _UUID.match(str(operation_id)):
            raise FrigateError("frigate_invalid_request", "作業識別碼不正確")
        existing = self.jobs.get(operation_id) or next(
            (j for j in self.data["jobs"] if j.get("jobId") == operation_id), None
        )
        if existing is not None:
            # A retried request after a lost response returns the same job.
            return _public_job(existing)
        if self.active is not None and not self.active.done():
            raise FrigateError("frigate_busy", "Frigate 正在處理其他攝影機，請稍候再試")
        job = {
            "jobId": operation_id,
            "kind": kind,
            "state": "running",
            "stage": "prepare",
            "message": "",
            "camera": fields.get("camera"),
            "label": fields.get("label"),
            "host": fields.get("host"),
            "startedAt": _now(),
            "finishedAt": None,
            "result": None,
            "error": None,
        }
        self.jobs[operation_id] = job
        self.data["jobs"] = [*self.data["jobs"], job][-10:]
        self.active = self.create_task(self._run(job, run), f"REXLiTE Frigate {kind}")
        return _public_job(job)

    async def _run(self, job: dict, run: Callable) -> None:
        with contextlib.suppress(Exception):
            await self._save()
        try:
            job["result"] = await run(job)
            job["state"] = "completed"
        except (FrigateError, CameraError) as err:
            job.update(state="failed", error={"code": err.code, "message": err.message})
        except Exception:  # noqa: BLE001 - the job record must always finish
            job.update(
                state="failed",
                error={
                    "code": "frigate_failed",
                    "message": "攝影機作業失敗，請重新整理狀態",
                },
            )
        finally:
            job["finishedAt"] = _now()
            job["message"] = ""
            with contextlib.suppress(Exception):
                await self._save()

    async def _add(self, job: dict, request: dict) -> dict:
        api = await self.api()
        config = await api.config()
        cameras = (
            config.get("cameras") if isinstance(config.get("cameras"), dict) else {}
        )
        go2rtc = config.get("go2rtc") if isinstance(config.get("go2rtc"), dict) else {}
        streams = (
            go2rtc.get("streams") if isinstance(go2rtc.get("streams"), dict) else {}
        )
        host = request["host"]
        for name, camera in cameras.items():
            if isinstance(camera, dict) and host in camera_hosts(name, camera, streams):
                label = camera.get("friendly_name") or name
                raise FrigateError(
                    "frigate_camera_exists", f"這台攝影機已在 Frigate（{label}）"
                )
        key = camera_key(request["label"], host, [*cameras, *streams])
        job["camera"] = key

        job.update(stage="streams", message="確認攝影機串流")
        username, password = request["username"], request["password"]
        main, sub = dict(request["main"]), request["sub"] and dict(request["sub"])
        for stream in (main, sub):
            if stream:
                checked = await rtsp_check(stream["uri"], username, password)
                codec = (checked["codecs"] or [""])[0]
                if codec and codec not in SUPPORTED_CODECS and stream is main:
                    raise FrigateError(
                        "frigate_codec_unsupported",
                        f"主串流為 {codec}，Frigate 錄影需要 H.264 或 H.265",
                    )
                # go2rtc wants the URL percent-encoded; Frigate's ffmpeg encodes itself.
                stream["source"] = with_credentials(stream["uri"], username, password)
                stream["direct"] = with_raw_credentials(
                    stream["uri"], username, password
                )

        job.update(stage="configure", message="寫入 Frigate 設定")
        restream = True
        try:
            await self.go2rtc.streams()
        except FrigateError:
            restream = False  # Frigate reads the camera directly instead.
        added_streams: list[str] = []
        try:
            if restream:
                # Live restreams let Frigate size the detect stream while it
                # validates the new configuration.
                await self.go2rtc.add(key, main["source"] + "#backchannel=0")
                added_streams.append(key)
                if sub:
                    await self.go2rtc.add(
                        f"{key}_sub", sub["source"] + "#backchannel=0"
                    )
                    added_streams.append(f"{key}_sub")

            placeholder = cameras.get(PLACEHOLDER_CAMERA)
            if isinstance(placeholder, dict) and is_placeholder(
                PLACEHOLDER_CAMERA, placeholder
            ):
                # Frigate's sample camera never streams or records.
                with contextlib.suppress(FrigateError):
                    await api.config_set({"cameras": {PLACEHOLDER_CAMERA: ""}})
            onvif = (
                {
                    "host": host,
                    "port": request["onvifPort"],
                    "user": username,
                    "password": password,
                }
                # Frigate expands {NAME} in these fields as environment
                # variables; stream URLs are percent-encoded instead.
                if request["onvifPort"]
                and username
                and not any(c in username + password for c in "{}")
                else None
            )
            block = camera_config(
                label=request["label"],
                key=key,
                main=main,
                sub=sub,
                restream=restream,
                record=request["record"],
                detect=request["detect"],
                onvif=onvif,
                software_decode=not is_rexlite_nvr(self.version),
            )
            data: dict[str, Any] = {"cameras": {key: block}}
            if restream:
                data["go2rtc"] = {
                    "streams": {
                        name: [
                            (main if name == key else sub)["source"] + "#backchannel=0"
                        ]
                        for name in added_streams
                    }
                }
            await api.config_set(data)
        except BaseException:
            for name in added_streams:
                await self.go2rtc.remove(name)
            raise

        try:
            restarted = await self._restart(job, api)
            job.update(stage="verify", message="等待攝影機畫面")
            fps = await self._wait_fps(api, key)
            if fps <= 0:
                raise FrigateError(
                    "frigate_stream_not_running",
                    "Frigate 未取得攝影機畫面，已還原設定；請確認串流編碼與網路",
                )
        except BaseException:
            job.update(stage="rollback", message="還原設定")
            with contextlib.suppress(Exception):
                await self._take_out(job, api, key, added_streams)
            raise
        snapshot = None
        with contextlib.suppress(FrigateError):
            image = await api.latest_jpeg(key, 240)
            snapshot = base64.b64encode(image).decode()
        self.data["managed"][key] = {
            "host": host,
            "label": request["label"],
            "addedAt": _now(),
            "operationId": job["jobId"],
        }
        await self._save()
        if request["password"]:
            await self.remember(host, request["username"], request["password"], "add")
        return {
            "camera": key,
            "label": request["label"],
            "fps": fps,
            "restream": restream,
            "restarted": restarted,
            "snapshot": snapshot,
        }

    async def _wait_fps(self, api: FrigateApi, key: str) -> float:
        """Frames per second once the camera streams, or 0 after the timeout."""

        deadline = time.monotonic() + self.verify_seconds
        if is_rexlite_nvr(self.version):
            deadline += GPU_FALLBACK_SECONDS
        while True:
            with contextlib.suppress(FrigateError):
                cameras = (await api.stats()).get("cameras") or {}
                current = cameras.get(key) if isinstance(cameras, dict) else None
                fps = float((current or {}).get("camera_fps") or 0)
                if fps > 0:
                    return round(fps, 1)
            if time.monotonic() >= deadline:
                return 0.0
            await self.sleep(2)

    async def _restart(self, job: dict, api: FrigateApi) -> bool:
        """Put saved settings into effect; returns whether Frigate restarted."""

        restarted = await api.restart()
        if restarted:
            job.update(stage="restart", message="重新啟動 Frigate（約 1 分鐘）")
            await self._wait_back(api)
        return restarted

    async def _wait_back(self, api: FrigateApi) -> None:
        deadline = time.monotonic() + self.restart_seconds
        await self.sleep(5)
        while time.monotonic() < deadline:
            with contextlib.suppress(FrigateError):
                if await api.version():
                    return
            await self.sleep(3)
        raise FrigateError(
            "frigate_unreachable", "Frigate 重新啟動後尚未恢復，請稍後檢查"
        )

    async def _take_out(
        self, job: dict, api: FrigateApi, key: str, restreams: list[str]
    ) -> bool:
        """Drop a camera and its restreams, and make Frigate stop it.

        Returns whether Frigate was restarted for it.
        """

        config = await api.config()
        if key in (config.get("cameras") or {}):
            await self._drain(job, api, key)
            config = await api.config()
        go2rtc = config.get("go2rtc") if isinstance(config.get("go2rtc"), dict) else {}
        streams = (
            go2rtc.get("streams") if isinstance(go2rtc.get("streams"), dict) else {}
        )
        data: dict[str, Any] = {}
        if key in (config.get("cameras") or {}):
            data["cameras"] = {key: ""}
        names = [name for name in restreams if name in streams]
        if names:
            data["go2rtc"] = {"streams": {name: "" for name in names}}
        if data:
            await api.config_set(data)
        for name in restreams:
            await self.go2rtc.remove(name)
        if "cameras" not in data:
            return False
        return await self._restart(job, api)

    async def _drain(self, job: dict, api: FrigateApi, *keys: str) -> None:
        """Stop cameras live so Frigate drops their cached recording segments."""

        job.update(stage="configure", message="停止攝影機錄影")
        for key in keys:
            for field, value in (("record", {"enabled": False}), ("enabled", False)):
                with contextlib.suppress(FrigateError):
                    await api.config_set(
                        {"cameras": {key: {field: value}}},
                        f"config/cameras/{key}/{field}",
                    )
        # Frigate's recording maintainer runs every 5 s.
        await self.sleep(self.drain_seconds)

    async def _remove(self, job: dict, camera: str) -> dict:
        api = await self.api()
        config = await api.config()
        cameras = (
            config.get("cameras") if isinstance(config.get("cameras"), dict) else {}
        )
        if camera not in cameras:
            raise FrigateError("frigate_camera_not_found", "Frigate 已沒有這台攝影機")
        current = cameras[camera] if isinstance(cameras[camera], dict) else {}
        job["label"] = str(current.get("friendly_name") or camera)
        go2rtc = config.get("go2rtc") if isinstance(config.get("go2rtc"), dict) else {}
        streams = (
            go2rtc.get("streams") if isinstance(go2rtc.get("streams"), dict) else {}
        )
        live = current.get("live") if isinstance(current.get("live"), dict) else {}
        # Only restreams this camera owns; another camera may share a stream.
        others = {
            str(urlsplit(str(i.get("path") or "")).path.strip("/"))
            for name, other in cameras.items()
            if name != camera and isinstance(other, dict)
            for i in ((other.get("ffmpeg") or {}).get("inputs") or [])
            if isinstance(i, dict)
        }
        owned = [
            name
            for name in dict.fromkeys(
                [camera, f"{camera}_sub", *(live.get("streams") or {}).values()]
            )
            if name in streams and name not in others
        ]
        # Kept for a later re-add: removing a camera does not forget its password.
        with contextlib.suppress(FrigateError, CameraError):
            access = camera_access(await api.raw_config(), camera)
            await self.remember(
                access["host"], access["username"], access["password"], "frigate"
            )
        job.update(stage="configure", message="更新 Frigate 設定")
        restarted = await self._take_out(job, api, camera, owned)
        self.data["managed"].pop(camera, None)
        await self._save()
        await self.plates.forget_camera(camera)
        return {"camera": camera, "removed": True, "restarted": restarted}

    # 攝影機設定 in backups (camera_backup.py) -------------------------------

    async def camera_backup(self) -> dict | None:
        """This hub's 攝影機設定 for a backup; None when Frigate has no camera.

        Read from Frigate's file as written (``/api/config/raw``): ``/api/config``
        hides camera passwords, and a restored camera needs them.
        """

        await self.load()
        api = await self.api()
        sections = camera_backup_sections(_yaml(await api.raw_config()))
        if not sections["cameras"]:
            return None
        return {
            "version": CAMERA_BACKUP_VERSION,
            "frigate": self.version,
            "decoding": self.data["decoding"],
            **sections,
        }

    async def start_restore(self, saved: dict, operation_id: str) -> dict:
        """Write a backup's 攝影機設定 back, as one ``restore`` job."""

        await self.load()
        count = len(_section(saved.get("cameras")))
        return self._start(
            "restore",
            operation_id,
            {"label": f"{count} 台攝影機"},
            lambda job: self._restore(job, saved),
        )

    async def _restore(self, job: dict, saved: dict) -> dict:
        """The backup's cameras replace Frigate's own; Frigate restarts once.

        Frigate checks a new file before it writes it, and keeps its own when
        it refuses one, so a refused backup changes nothing. A camera the
        backup does not have is switched off live first, like a removal
        (``_drain``): the file is written with it switched off, then without
        it. When Frigate refuses the backup's cameras as they were saved (a
        Frigate of another version), they go in with what the hub itself
        writes for a camera (``trim_camera``).
        """

        api = await self.api()
        job.update(stage="prepare", message="讀取 Frigate 設定")
        live = _yaml(await api.raw_config())
        if not live:
            raise FrigateError("frigate_failed", "無法讀取 Frigate 設定")
        continuous = _continuous(await api.config(fresh=True))
        decoding = "nvr" if is_rexlite_nvr(self.version) else "hub"
        plan = {
            "live": live,
            "saved": saved,
            "continuous": continuous,
            "decoding": decoding,
        }
        target = restored_config(**plan)
        changes = restore_changes(live, target)
        result: dict[str, Any] = {
            "cameras": len(target["cameras"]),
            "added": len(changes["added"]),
            "removed": len(changes["removed"]),
            "changed": len(changes["changed"]),
            "restarted": False,
            "trimmed": False,
        }
        if not changes["same"]:
            await self._write_restore(job, api, plan, target, changes, result)
        self.data["decoding"] = decoding
        try:
            result["alarms"] = await self._point_alarms(job, list(target["cameras"]))
        except Exception:  # noqa: BLE001 - the cameras are back either way
            _LOGGER.warning("Plate cameras could not be pointed here", exc_info=True)
            result["alarms"] = None
        return result

    async def _write_restore(
        self,
        job: dict,
        api: FrigateApi,
        plan: dict,
        target: dict,
        changes: dict,
        result: dict,
    ) -> None:
        live = plan["live"]
        cameras = _section(live.get("cameras"))
        live_streams = _section(_section(live.get("go2rtc")).get("streams"))
        streams = _section(_section(target.get("go2rtc")).get("streams"))
        draining = [name for name in changes["removed"] if name in cameras]

        added: list[str] = []
        try:
            running = await self.go2rtc.streams()
        except FrigateError:
            running = None  # Frigate reads the cameras directly instead.
        if running is not None:
            # Live restreams, so Frigate can size a detect stream as it checks
            # the file; go2rtc reads its own streams only when it restarts.
            job.update(stage="streams", message="建立攝影機串流")
            for name, source in streams.items():
                first = _first_source(source)
                if first and (name not in running or live_streams.get(name) != source):
                    with contextlib.suppress(FrigateError):
                        await self.go2rtc.add(name, first)
                        added.append(name)

        job.update(stage="configure", message="寫入攝影機設定")
        try:
            target = await self._check_restore(api, plan, target, draining, result)
        except BaseException:
            # Frigate kept its file: so does go2rtc.
            for name in added:
                previous = _first_source(live_streams.get(name))
                if previous:
                    with contextlib.suppress(FrigateError):
                        await self.go2rtc.add(name, previous)
                else:
                    await self.go2rtc.remove(name)
            raise
        if draining:
            await self._drain(job, api, *draining)
            job.update(stage="configure", message="寫入攝影機設定")
            await api.config_save(_dump_yaml(target))

        result["restarted"] = await self._restart(job, api)
        for name in live_streams:
            if name not in streams:
                await self.go2rtc.remove(name)
        for name in changes["removed"]:
            self.data["managed"].pop(name, None)
        await self._save()

    async def _check_restore(
        self,
        api: FrigateApi,
        plan: dict,
        target: dict,
        draining: list[str],
        result: dict,
    ) -> dict:
        """Write ``target`` with the cameras about to go still in it, off.

        Frigate checks the file first. When it refuses the backup's cameras as
        they were saved, they go in with what the hub itself writes for a
        camera. Returns the configuration Frigate took.
        """

        live = plan["live"]
        try:
            await api.config_save(_dump_yaml(staged_config(target, live, draining)))
            return target
        except FrigateError as err:
            if err.code != "frigate_config_rejected":
                raise
        target = restored_config(**plan, trim=True)
        try:
            await api.config_save(_dump_yaml(staged_config(target, live, draining)))
        except FrigateError as err:
            if err.code != "frigate_config_rejected":
                raise
            raise FrigateError(
                "frigate_config_rejected",
                "Frigate 未接受備份裡的攝影機設定，原設定已保留",
            ) from err
        result["trimmed"] = True
        return target

    async def _point_alarms(self, job: dict, cameras: list[str]) -> dict | None:
        """License plate cameras report to this hub, whose address may be new.

        Only cameras set up in one tap (``vigi_setup``), the same way; a camera
        that already reports here is left as it is.
        """

        settings = await self.plates.cameras()
        names = [name for name in cameras if (settings.get(name) or {}).get("setupAt")]
        if not names:
            return None
        job.update(stage="alarm", message="更新車牌攝影機的警報伺服器")
        counts = {"kept": 0, "updated": 0, "added": 0, "failed": 0}
        for name in names:
            try:
                async with self.web_locks.setdefault(name, asyncio.Lock()):
                    access, web = await self._web(name)
                    target = await self._alarm_server(name, access["host"])
                    if not target["host"]:
                        raise CameraError(
                            "camera_alarm_server_failed",
                            "找不到主機與攝影機同網段的位址",
                        )
                    outcome = await web.point_alarm_server(
                        target["host"], target["port"], target["path"]
                    )
            except (CameraError, FrigateError):
                counts["failed"] += 1
            else:
                counts[outcome] = counts.get(outcome, 0) + 1
        return counts

    async def _configure(self, job: dict, camera: str, changes: dict) -> dict:
        api = await self.api()
        config = await api.config()
        cameras = (
            config.get("cameras") if isinstance(config.get("cameras"), dict) else {}
        )
        current = cameras.get(camera)
        if not isinstance(current, dict):
            raise FrigateError("frigate_camera_not_found", "Frigate 已沒有這台攝影機")
        job["label"] = str(current.get("friendly_name") or camera)
        sections = settings_patch(current, changes)
        before = camera_settings(current)
        # The display name belongs to no section (see the module docstring).
        renamed: dict[str, str] = {}
        if "name" in changes and changes["name"] != current.get("friendly_name"):
            renamed["friendly_name"] = changes["name"]
        job.update(stage="configure", message="寫入 Frigate 設定")
        restarted, fps = False, None
        # See the module docstring: recording only starts after a restart.
        if changes.get("record") is True and not before["record"]:
            await api.config_set({"cameras": {camera: {**sections, **renamed}}})
            restarted = await self._restart(job, api)
            job.update(stage="verify", message="等待攝影機畫面")
            fps = await self._wait_fps(api, camera)
        else:
            if renamed:
                await api.config_set({"cameras": {camera: renamed}}, live=True)
            for section, value in sections.items():
                await api.config_set(
                    {"cameras": {camera: {section: value}}},
                    f"config/cameras/{camera}/{section}",
                )
        # Bypasses nginx's 5 s cache of /api/config and refreshes it, so the
        # next status already shows the new settings and name.
        fresh = (await api.config(fresh=True)).get("cameras", {}).get(camera)
        after = fresh if isinstance(fresh, dict) else {}
        return {
            "camera": camera,
            "name": str(after.get("friendly_name") or camera),
            "restarted": restarted,
            "fps": fps,
            "settings": camera_settings(after),
        }

    # Camera-side settings (ONVIF) --------------------------------------------

    async def _control(self, camera: str) -> tuple[FrigateApi, CameraControl, str]:
        if not _CAMERA.match(camera):
            raise FrigateError("frigate_invalid_request", "攝影機名稱不正確")
        api = await self.api()
        raw = await api.raw_config()
        access = camera_access(raw, camera)
        label = f"{camera} {camera_label(raw, camera)}"
        control = CameraControl(self.session, access, label=label)
        await control.connect()
        return api, control, raw

    async def camera_info(self, msg: dict) -> dict:
        camera = str(msg.get("camera") or "")
        async with self.camera_locks.setdefault(camera, asyncio.Lock()):
            api, control, raw = await self._control(camera)
            info = await control.info(self.time_zone())
            self.ptz_axes[camera] = info["ptz"] or {}
            # Also catches 畫質 changed on the camera's own page or app.
            await self._name_live_streams(api, raw, camera, control, info["quality"])
            # Whether 通話 reaches the camera is known only once someone calls
            # (``webrtc``'s ``talk``): the hub opens no camera connection just
            # to ask. ONVIF's list of audio outputs is not used either: the
            # VIGI C540V has a speaker yet lists none, so 0.1.69 said False.
            return {"camera": camera, **info, "speaker": None}

    async def _zone_by_page(
        self, camera: str, control: CameraControl, zone: dict
    ) -> dict:
        """Write the hub's zone the way the camera's own web page does.

        For a TP-Link VIGI / InSight whose local time no ONVIF spelling moved.
        ``page`` in the result says how it went: ``written``, or the reason it
        was not. Its password is the one Frigate uses, and only ``admin``'s
        signs in to the page: another user's would count as a failed login.
        """

        access, wanted = control.access, zone["wantedMinutes"]
        if access.get("username") != VIGI_USERNAME:
            return {**zone, "page": "not_admin"}
        try:
            async with self.web_locks.setdefault(camera, asyncio.Lock()):
                web = VigiWeb(self.session, access["host"], access["password"])
                await web.set_zone(self.time_zone(), wanted)
        except CameraError as err:
            return {**zone, "page": err.code}
        shown = await control.zone_offset(wanted, self.sleep)
        return {
            **zone,
            "applied": None if shown is None else shown == wanted,
            "page": "written",
            "pageOffsetMinutes": shown,
        }

    def _busy(self) -> bool:
        """A camera job runs; it may be rewriting or restarting Frigate."""

        return self.active is not None and not self.active.done()

    async def _name_live_streams(
        self,
        api: FrigateApi,
        raw: str,
        camera: str,
        control: CameraControl,
        quality: list[dict] | None,
        *,
        exact: bool = False,
    ) -> tuple[dict[str, dict], dict[str, str] | None]:
        """Name the camera's live streams after its sizes (module docstring).

        Returns which ONVIF stream each restream plays and the new names (None
        when nothing changed). The stream addresses are only asked for when
        the profile order would rename something, or ``exact`` asks. Best
        effort: a failure is logged and leaves the names as they were.
        """

        matched: dict[str, dict] = {}
        try:
            sources = stream_sources(raw, camera)
            current = _camera_section(raw, camera)
            live = current.get("live") if isinstance(current.get("live"), dict) else {}
            streams = (
                live.get("streams") if isinstance(live.get("streams"), dict) else {}
            )
            if not quality or not sources:
                return matched, None
            matched = match_restreams(quality, {}, sources)
            if not exact and renamed_streams(streams, camera, matched) is None:
                return matched, None
            profiles = [s["profile"] for s in quality if s.get("profile")]
            uris = await control.stream_uris(profiles)
            matched = match_restreams(quality, uris, sources)
            renamed = renamed_streams(streams, camera, matched)
            if renamed is None or self._busy():
                return matched, None
            await api.set_live_streams(camera, renamed)
            return matched, renamed
        except (FrigateError, CameraError) as err:
            _LOGGER.warning(
                "Could not rename the live streams of %s: %s", camera, err.message
            )
        except Exception:  # noqa: BLE001 - the camera's settings still answer
            _LOGGER.exception("Could not rename the live streams of %s", camera)
        return matched, None

    async def _follow_detect(
        self,
        raw: str,
        camera: str,
        matched: dict[str, dict],
        profile: str,
        before: tuple[Any, Any],
    ) -> bool:
        """Start the restart that gives ``detect`` the stream's new shape, if due.

        The camera has already changed; nothing here may fail the request.
        """

        try:
            current = _camera_section(raw, camera)
            size = detect_resize(current, camera, matched, profile, before)
            if size is None:
                return False
            await self.load()
            label = str(current.get("friendly_name") or camera)[:60]
            self._start(
                "configure",
                str(uuid.uuid4()),
                {"camera": camera, "label": label},
                lambda job: self._resize_detect(job, camera, size),
            )
        except FrigateError as err:
            # Another camera job runs. Frigate keeps scaling detect frames to
            # the old size until the next 畫質 change.
            _LOGGER.warning(
                "Kept the detect size of %s for now: %s", camera, err.message
            )
            return False
        except Exception:  # noqa: BLE001 - the 畫質 change itself went through
            _LOGGER.exception("Could not follow the new detect size of %s", camera)
            return False
        return True

    async def _resize_detect(
        self, job: dict, camera: str, size: tuple[int, int]
    ) -> dict:
        """``detect`` takes the stream's new size; Frigate reads it at start only."""

        api = await self.api()
        width, height = size
        job.update(stage="configure", message="寫入新的畫面尺寸")
        await api.config_set(
            {"cameras": {camera: {"detect": {"width": width, "height": height}}}}
        )
        restarted = await self._restart(job, api)
        job.update(stage="verify", message="等待攝影機畫面")
        fps = await self._wait_fps(api, camera)
        return {
            "camera": camera,
            "restarted": restarted,
            "fps": fps,
            "detect": {"width": width, "height": height},
        }

    async def camera_control(self, msg: dict) -> dict:
        camera, op = str(msg.get("camera") or ""), str(msg.get("op") or "")
        async with self.camera_locks.setdefault(camera, asyncio.Lock()):
            if op == "move":
                # The platform hides these controls; an older one, or a call
                # made by hand, gets an answer instead of a move that does
                # nothing. Unknown (no camera_info since start) moves.
                zoom = str(msg.get("direction") or "").startswith("zoom")
                known = self.ptz_axes.get(camera, {})
                if known.get("zoom" if zoom else "panTilt") is False:
                    raise CameraError(
                        "camera_unsupported",
                        "這台攝影機不能變焦" if zoom else "這台攝影機不能轉動",
                    )
            api, control, raw = await self._control(camera)
            result: dict[str, Any] = {"camera": camera, "op": op}
            if op == "move":
                await control.move(
                    msg["direction"],
                    float(msg.get("speed", 0.5)),
                    float(msg.get("seconds", 0.5)),
                )
                if msg.get("snapshot", True):
                    result["snapshot"] = await self._settled_frame(api, camera, 0.6)
            elif op == "stop":
                await control.stop()
            elif op == "goto":
                await control.goto(msg["token"])
                # GotoPreset returns at once; the camera turns for a moment.
                if msg.get("snapshot", True):
                    result["snapshot"] = await self._settled_frame(api, camera, 2.5)
            elif op == "save_preset":
                name = re.sub(r"\s+", " ", str(msg.get("name") or "")).strip()
                if not name or any(ord(c) < 32 for c in name):
                    raise FrigateError("frigate_invalid_request", "請輸入預置點名稱")
                result["token"] = await control.save_preset(name, msg.get("token"))
                result["presets"] = await control.presets()
            elif op == "remove_preset":
                await control.remove_preset(msg["token"])
                result["presets"] = await control.presets()
            elif op == "image":
                changes = dict(msg.get("image") or {})
                if not changes:
                    raise FrigateError("frigate_invalid_request", "沒有要變更的設定")
                await control.set_image(changes)
                result["image"] = await control.image()
            elif op == "quality":
                changes = dict(msg.get("quality") or {})
                profile = str(msg.get("profile") or "")
                if not profile or not changes:
                    raise FrigateError("frigate_invalid_request", "沒有要變更的設定")
                before = await control.set_quality(profile, changes)
                result["quality"] = await control.quality()
                after = next(
                    (s for s in result["quality"] if s.get("profile") == profile), {}
                )
                # Frigate and the MAX'Is App name streams by size: follow it.
                matched, renamed = await self._name_live_streams(
                    api,
                    raw,
                    camera,
                    control,
                    result["quality"],
                    exact=(after.get("width"), after.get("height")) != before,
                )
                if renamed:
                    result["liveStreams"] = renamed
                result["restarting"] = await self._follow_detect(
                    raw, camera, matched, profile, before
                )
            elif op == "clock":
                zone = await control.set_clock(
                    bool(msg.get("ntp")),
                    str(msg.get("server") or DEFAULT_NTP),
                    self.time_zone(),
                    self.sleep,
                )
                if zone["applied"] is False:
                    zone = await self._zone_by_page(camera, control, zone)
                await self.sleep(1)
                # ``zone``: the spellings written and what the camera's local
                # time then showed (``applied`` false: none of them took).
                result["clock"] = {
                    **await control.clock(self.time_zone()),
                    "zone": zone,
                }
            else:
                raise FrigateError("frigate_invalid_request", "不支援的攝影機操作")
            return result

    async def webrtc(self, msg: dict) -> dict:
        """Answer a browser's WebRTC offer with the hub's go2rtc.

        Only this exchange crosses the cloud; video and voice then flow
        browser ↔ hub directly (or through TURN when no direct path exists).
        Talking needs the camera's ONVIF audio backchannel, which the
        Frigate restreams switch off (``#backchannel=0``), so it uses a
        separate ``<camera>_talk`` restream that go2rtc opens on demand.
        ``talk`` says whether that restream's camera offers the backchannel:
        go2rtc answers ``sendrecv`` audio either way.
        """

        camera = str(msg.get("camera") or "")
        if not _CAMERA.match(camera):
            raise FrigateError("frigate_invalid_request", "攝影機名稱不正確")
        offer = str(msg.get("offer") or "")
        if not offer.startswith("v=0"):
            raise FrigateError("frigate_invalid_request", "連線參數不正確")
        quality = "main" if msg.get("quality") == "main" else "sub"
        talk = bool(msg.get("talk"))
        api = await self.api()
        sources = stream_sources(await api.raw_config(), camera)
        if not sources:
            raise FrigateError(
                "frigate_live_unavailable", "這台攝影機沒有可即時觀看的串流"
            )
        if quality not in sources:
            quality = next(iter(sources))
        name = camera if quality == "main" else f"{camera}_sub"
        if talk:
            name = f"{camera}_talk"
            # Credentials stay on this hub: go2rtc gets them from here only.
            await self.go2rtc.add(name, sources[quality])
        answer = await self.go2rtc.webrtc(name, offer)
        return {
            "camera": camera,
            "quality": quality,
            "qualities": sorted(sources, key=("main", "sub").index),
            "talk": talk and await self._takes_sound(name, answer),
            "answer": answer,
        }

    async def _takes_sound(self, name: str, answer: str) -> bool:
        """After a talk offer: whether the camera can take the microphone.

        go2rtc has connected the restream's camera for this call, so its
        producer lists the backchannel if there is one. When go2rtc cannot
        say, the answer decides, as before 0.1.70.
        """

        with contextlib.suppress(FrigateError):
            found = backchannel(await self.go2rtc.stream(name))
            if found is not None:
                return found
        return accepts_audio(answer)

    # Recordings and playback (歷史紀錄) ---------------------------------------

    async def recordings(self, msg: dict) -> dict:
        """A camera's recordings between ``start`` and ``end``, for 歷史紀錄.

        ``periods`` are the recorded stretches, ``events`` Frigate's alerts and
        detections, ``days`` every day (in the hub's time zone) with recordings
        and ``record`` whether the camera records now.
        """

        camera = _camera_arg(msg)
        start, end = _window(msg, MAX_RECORDINGS_SECONDS)
        api = await self.api()
        config = await api.config()
        cameras = (
            config.get("cameras") if isinstance(config.get("cameras"), dict) else {}
        )
        current = cameras.get(camera)
        if not isinstance(current, dict):
            raise FrigateError("frigate_camera_not_found", "Frigate 已沒有這台攝影機")
        record = (
            current.get("record") if isinstance(current.get("record"), dict) else {}
        )
        # Frigate's defaults for after / before are fixed when it starts: send both.
        segments = recording_segments(
            await api.get(
                f"/{camera}/recordings",
                params={"after": start, "before": end},
                seconds=15,
            )
        )
        result: dict[str, Any] = {
            "camera": camera,
            "record": record.get("enabled") is True,
            "start": start,
            "end": end,
            "periods": recording_periods(segments, start, end),
            "events": [],
            "days": [],
        }
        # The timeline shows without them. Every review item, seen or not:
        # ``reviewed=1`` would list only the ones someone has marked seen.
        with contextlib.suppress(FrigateError):
            result["events"] = review_events(
                await api.get(
                    "/review",
                    params={
                        "cameras": camera,
                        "after": start,
                        "before": end,
                        "limit": MAX_RECORDING_EVENTS,
                    },
                    seconds=10,
                )
            )
        with contextlib.suppress(FrigateError):
            result["days"] = recording_days(
                await api.get(
                    "/recordings/summary",
                    params={"timezone": self.time_zone() or "utc", "cameras": camera},
                    seconds=10,
                )
            )
        return result

    async def playback(self, msg: dict) -> dict:
        """Answer a browser's WebRTC offer with a camera's recordings.

        Like ``webrtc``, but go2rtc plays a stream made for this playback from
        Frigate's VOD (see the module docstring). It begins at ``start``, the
        start of the recording that holds the time asked for, plays until
        ``end`` (an hour at most), and ``timeline`` says where its seconds fall.
        """

        camera = _camera_arg(msg)
        offer = str(msg.get("offer") or "")
        if not offer.startswith("v=0"):
            raise FrigateError("frigate_invalid_request", "連線參數不正確")
        wanted, end = _window(msg, MAX_PLAYBACK_SECONDS)
        api = await self.api()
        # From a minute earlier: the recording that holds ``wanted`` began up
        # to a segment before it, and another may overlap that one's start.
        segments = recording_segments(
            await api.get(
                f"/{camera}/recordings",
                params={"after": max(0, wanted - 60), "before": end},
                seconds=10,
            )
        )
        start = playback_start(segments, wanted)
        timeline = [] if start is None else playback_timeline(segments, start, end)
        if start is None or not timeline:
            raise FrigateError("frigate_no_recordings", "這段時間沒有錄影")
        await self._prune_playbacks(limit=True)
        name = f"rexlite_playback_{secrets.token_hex(4)}_{camera}"
        # A millisecond in, so the VOD leaves out a recording that ends where
        # this one starts.
        source = PLAYBACK_SOURCE.format(
            camera=camera, start=f"{start + 0.001:.3f}", end=end
        )
        self.playback_pending.add(name)
        self.played = True
        try:
            await self.go2rtc.add(name, source)
            answer = await self.go2rtc.webrtc(name, offer)
        except FrigateError as err:
            await self.go2rtc.remove(name)
            if err.code == "frigate_unreachable":
                raise
            raise FrigateError(
                "frigate_playback_failed", "錄影回放連線失敗，請稍後再試"
            ) from err
        finally:
            self.playback_pending.discard(name)
        return {
            "camera": camera,
            "start": timeline[0]["start"],
            "end": end,
            "timeline": timeline,
            "answer": answer,
        }

    async def _prune_playbacks(self, *, limit: bool = False) -> None:
        """Remove playback streams nobody watches.

        With ``limit``, refuse another playback while ``MAX_PLAYBACKS`` play.
        """

        playing = len(self.playback_pending)
        for name, info in (await self.go2rtc.streams()).items():
            if not _PLAYBACK.match(name) or name in self.playback_pending:
                continue
            if isinstance(info, dict) and info.get("consumers"):
                playing += 1
            else:
                await self.go2rtc.remove(name)
        if limit and playing >= MAX_PLAYBACKS:
            raise FrigateError(
                "frigate_playback_busy", "同時回放的畫面已達上限，請先關閉其他回放"
            )

    async def prune_playbacks(self) -> None:
        """The minute timer's cleanup, once this HA has started a playback."""

        if self.played:
            with contextlib.suppress(FrigateError):
                await self._prune_playbacks()

    # VIGI OpenAPI and license plates ----------------------------------------

    async def _openapi(self, camera: str) -> tuple[dict, VigiOpenApi]:
        if not _CAMERA.match(camera):
            raise FrigateError("frigate_invalid_request", "攝影機名稱不正確")
        api = await self.api()
        raw = await api.raw_config()
        access = camera_access(raw, camera)
        access["label"] = camera_label(raw, camera)
        return access, VigiOpenApi(
            self.session, access["host"], access["password"], tokens=self.vigi_tokens
        )

    async def _open_gate(self, camera: str) -> None:
        _access, openapi = await self._openapi(camera)
        await openapi.open_gate()

    async def _web(self, camera: str) -> tuple[dict, VigiWeb]:
        """The camera's web page API, signed in with the password Frigate uses."""

        if not _CAMERA.match(camera):
            raise FrigateError("frigate_invalid_request", "攝影機名稱不正確")
        access = camera_access(await (await self.api()).raw_config(), camera)
        return access, VigiWeb(self.session, access["host"], access["password"])

    async def _openapi_ready(self, camera: str) -> None:
        """Wait (about 30 s) for a just-enabled OpenAPI to answer."""

        last: CameraError | None = None
        for attempt in range(10):
            if attempt:
                await self.sleep(3)
            try:
                _access, openapi = await self._openapi(camera)
                await openapi.device()
                return
            except CameraError as err:
                if err.code not in DOWN:
                    raise
                last = err
        raise last or CameraError("camera_unreachable", "OpenAPI 沒有回應")

    async def _web_ready(self, camera: str) -> bool:
        """Set up in one tap: the camera's web page API takes the hub's password,
        so it stands in when OpenAPI cannot be reached."""

        return bool((await self.plates.cameras()).get(camera, {}).get("setupAt"))

    async def _openapi_or_web(self, camera: str, run: Callable, fallback: Callable):
        """``run(openapi)``; when OpenAPI is unreachable on a set-up camera,
        ``fallback(web)`` through the camera's web page API instead."""

        _access, openapi = await self._openapi(camera)
        try:
            return await run(openapi)
        except CameraError as err:
            if err.code not in DOWN or not await self._web_ready(camera):
                raise
        _access, web = await self._web(camera)
        return await fallback(web)

    async def vigi_setup(self, msg: dict) -> dict:
        """One tap for what an installer would otherwise do on the camera's page.

        OpenAPI on (and answering); on license plate models also recognition
        on, the Alarm Server pointed at this hub, the gate opened by the camera
        itself for an allowed plate (自動開閘, on unless switched off before)
        and the camera's allow / block list merged into the platform's, then
        kept equal to it. Each step reports on its own and the rest still runs.
        """

        camera = str(msg.get("camera") or "")
        steps: list[dict] = []

        def step(
            name: str, error: CameraError | None = None, state: str = "ok"
        ) -> None:
            steps.append(
                {
                    "id": name,
                    "state": "failed" if error else state,
                    "message": error.message if error else None,
                }
            )

        async with self.web_locks.setdefault(camera, asyncio.Lock()):
            access, web = await self._web(camera)
            result: dict[str, Any] = {
                "camera": camera,
                "host": access["host"],
                "model": None,
                "lpr": False,
                "steps": steps,
            }
            try:
                await web.login()
                device = await web.device()
            except CameraError as err:
                step("login", err)
                return result
            step("login")
            result["model"] = device["model"]
            result["lpr"] = "LPR" in str(device["model"] or "").upper()
            try:
                await web.enable_openapi()
                await self._openapi_ready(camera)
            except CameraError as err:
                # Name which side failed: the switch, or OpenAPI itself.
                reason = getattr(err, "reason", err.message)
                with contextlib.suppress(CameraError):
                    server = await web.openapi()
                    if server["enabled"]:
                        if server["port"] != OPENAPI_PORT:
                            reason += f"；攝影機的 OpenAPI 埠設為 {server['port']}"
                        text = f"已開啟但連不上（{reason}）"
                        if result["lpr"]:
                            text += "，紀錄與開閘改走攝影機網頁"
                        err = CameraError(err.code, text)
                    else:
                        err = CameraError(err.code, "攝影機沒有套用 OpenAPI 開關")
                step("openapi", err)
            else:
                step("openapi")
            if not result["lpr"]:
                return result

            try:
                await web.enable_plates()
            except CameraError as err:
                step("recognition", err)
            else:
                step("recognition")

            try:
                target = await self._alarm_server(camera, access["host"])
                if not target["host"]:
                    raise CameraError(
                        "camera_alarm_server_failed", "找不到主機與攝影機同網段的位址"
                    )
                await web.point_alarm_server(
                    target["host"], target["port"], target["path"]
                )
            except CameraError as err:
                step("alarm", err)
            else:
                step("alarm")

            auto = (await self.plates.cameras()).get(camera, {}).get("autoGate")
            auto = auto is not False
            try:
                await web.set_gate(auto)
            except CameraError as err:
                step("gate", err)
                await self.plates.set_camera(camera, cameraGate=False)
            else:
                step("gate")
                await self.plates.set_camera(camera, autoGate=auto, cameraGate=True)

            try:
                rows = await web.plates()
                entries = await self.plates.entries()
                zone = zone_of(self.time_zone())
                merged = merge_rows(entries, rows, zone)
                if len(merged) != len(entries):
                    await self.plates.replace(merged)
                pending = sum(map(len, plan_sync(merged, rows, zone)))
            except CameraError as err:
                step("list", err)
            else:
                step("list", state="running" if pending else "ok")
                result["merged"] = len(merged) - len(entries)
                await self.plates.set_camera(
                    camera,
                    cameraList=True,
                    listSync={"state": "ok", "at": _now(), "total": len(merged)},
                )
                if pending:
                    self._sync_plates_later(camera)
            await self.plates.set_camera(camera, setupAt=_now())
            result["plates"] = await self.plates.camera_settings(camera)
        return result

    def _sync_plates_later(self, camera: str) -> None:
        """Copy the platform's list to the camera; a newer save restarts it."""

        running = self.plate_syncs.get(camera)
        if running is not None and not running.done():
            running.cancel()
        self.plate_syncs[camera] = self.create_task(
            self._sync_plates(camera), f"rexlite_lpr_sync_{camera}"
        )

    async def _sync_plates(self, camera: str) -> None:
        await self.plates.set_camera(
            camera, listSync={"state": "running", "at": _now()}
        )
        try:
            async with self.web_locks.setdefault(camera, asyncio.Lock()):
                _access, web = await self._web(camera)
                entries = await self.plates.entries()
                rows = await web.plates()
                adds, updates, removals = plan_sync(
                    entries, rows, zone_of(self.time_zone())
                )
                await web.apply_plates(adds, updates, removals)
        except (CameraError, FrigateError) as err:
            outcome = {"state": "failed", "message": err.message}
        except Exception:  # noqa: BLE001 - the state must not stay "running"
            outcome = {"state": "failed", "message": "名單同步到攝影機失敗"}
        else:
            outcome = {
                "state": "ok",
                "total": len(entries),
                "added": len(adds),
                "updated": len(updates),
                "removed": len(removals),
            }
        await self.plates.set_camera(camera, listSync={**outcome, "at": _now()})

    async def _onvif_device(self, access: dict) -> dict:
        """Manufacturer and model over ONVIF, for a camera whose OpenAPI is off."""

        control = CameraControl(self.session, access, seconds=4)
        with contextlib.suppress(CameraError):
            await control.connect()
            if control.client is not None:
                return await control.client.device_information()
        return {}

    async def _alarm_server(self, camera: str, host: str) -> dict:
        """What to enter in the camera's 設定 → 事件 → Alarm Server."""

        addresses: list[str] = []
        if self.interfaces is not None:
            with contextlib.suppress(Exception):
                addresses = list(await self.interfaces())
        return {
            "host": nearest_address(addresses, host),
            "port": self.http_port(),
            "path": f"/api/webhook/{await self.plates.webhook_id()}",
            "protocol": "HTTP",
            "lastContact": await self.plates.last_contact(camera),
        }

    async def vigi_info(self, msg: dict) -> dict:
        """The camera's own OpenAPI settings; a section it lacks is null."""

        camera = str(msg.get("camera") or "")
        async with self.vigi_locks.setdefault(camera, asyncio.Lock()):
            access, openapi = await self._openapi(camera)
            result: dict[str, Any] = {
                "camera": camera,
                "host": access["host"],
                "openapi": {"state": "ok", "port": OPENAPI_PORT, "message": None},
                "device": None,
                "vigi": False,
                "lpr": False,
                "dayNight": None,
                "video": None,
                "sdCard": None,
                "plates": None,
            }
            try:
                device = await openapi.device()
            except CameraError as err:
                result["openapi"].update(
                    state=_OPENAPI_STATES.get(err.code, "error"), message=err.message
                )
                onvif = await self._onvif_device(access)
                device = {
                    "model": onvif.get("model") or None,
                    "alias": None,
                    "firmware": onvif.get("firmware") or None,
                    "hardware": None,
                    "mac": None,
                }
            else:
                for key, read in (
                    ("dayNight", openapi.day_night),
                    ("video", openapi.video_code),
                    ("sdCard", openapi.sd_card),
                ):
                    with contextlib.suppress(CameraError):
                        result[key] = await read()
            model = str(device.get("model") or "")
            result["device"] = device
            result["vigi"] = result["openapi"]["state"] == "ok" or bool(
                re.search(r"vigi|insight", model, re.IGNORECASE)
            )
            result["lpr"] = "LPR" in model.upper()
            # Gate, records and trigger work without OpenAPI once set up.
            result["web"] = await self._web_ready(camera)
            if result["lpr"]:
                result["plates"] = {
                    **await self.plates.camera_settings(camera),
                    "alarmServer": await self._alarm_server(camera, access["host"]),
                }
            return result

    async def vigi_control(self, msg: dict) -> dict:
        camera, op = str(msg.get("camera") or ""), str(msg.get("op") or "")
        async with self.vigi_locks.setdefault(camera, asyncio.Lock()):
            access, openapi = await self._openapi(camera)
            result: dict[str, Any] = {"camera": camera, "op": op}
            if op == "gate":
                await self._openapi_or_web(
                    camera, lambda api: api.open_gate(), lambda web: web.open_gate()
                )
                await self.plates.log_manual(camera, access["label"])
            elif op == "auto_gate":
                enabled = bool(msg.get("enabled"))
                if (await self.plates.camera_settings(camera))["cameraGate"]:
                    # The camera opens the gate itself: switch its own rule.
                    async with self.web_locks.setdefault(camera, asyncio.Lock()):
                        _access, web = await self._web(camera)
                        await web.set_gate(enabled)
                result["plates"] = await self.plates.set_camera(
                    camera, autoGate=enabled
                )
            elif op == "lpr_trigger":
                video, alarm = bool(msg.get("video")), bool(msg.get("alarm"))
                if not (video or alarm):
                    raise FrigateError(
                        "frigate_invalid_request", "至少要開啟一種觸發方式"
                    )
                await self._openapi_or_web(
                    camera,
                    lambda api: api.set_lpr_trigger(video, alarm),
                    lambda web: web.set_trigger(video, alarm),
                )
                result["plates"] = await self.plates.set_camera(
                    camera, trigger={"video": video, "alarm": alarm}
                )
            elif op == "day_night":
                await openapi.set_day_night(str(msg.get("mode") or ""))
                result["dayNight"] = await openapi.day_night()
            elif op == "video_code":
                await openapi.set_video_code(msg.get("main"), msg.get("sub"))
                with contextlib.suppress(CameraError):
                    result["video"] = await openapi.video_code()
            else:
                raise FrigateError("frigate_invalid_request", "不支援的攝影機操作")
            return result

    async def lpr_records(self, msg: dict) -> dict:
        """The camera's own plate records (kept on its microSD card)."""

        camera = str(msg.get("camera") or "")
        end = int(msg["end"] if msg.get("end") is not None else time.time())
        start = int(msg["start"] if msg.get("start") is not None else end - 86400)
        if start >= end or end - start > MAX_RECORD_DAYS * 86400:
            raise FrigateError(
                "frigate_invalid_request", f"查詢區間需在 {MAX_RECORD_DAYS} 天內"
            )
        query = (
            start,
            end,
            int(msg.get("page") or 1),
            int(msg.get("perPage") or 20),
            normalize_plate(msg.get("plate")),
        )
        async with self.vigi_locks.setdefault(camera, asyncio.Lock()):
            found = await self._openapi_or_web(
                camera,
                lambda api: api.plate_records(*query),
                lambda web: web.plate_records(*query),
            )
        return {"camera": camera, "start": start, "end": end, **found}

    async def lpr_image(self, msg: dict) -> dict:
        """One record's pictures; only the ones asked for cross the cloud."""

        camera = str(msg.get("camera") or "")
        want = str(msg.get("which") or "thumbnail")
        async with self.vigi_locks.setdefault(camera, asyncio.Lock()):
            _access, openapi = await self._openapi(camera)
            try:
                images = await openapi.plate_images(
                    int(msg["time"]), msg.get("thumbId"), msg.get("backgroundId")
                )
            except CameraError as err:
                # The web page streams pictures over its own media channel.
                if err.code in DOWN:
                    raise CameraError(
                        err.code, "車牌圖片需要攝影機 OpenAPI（目前連不上）"
                    ) from err
                raise
        return {
            "camera": camera,
            "time": int(msg["time"]),
            "contentType": "image/jpeg",
            "thumbnail": images["thumbnail"] if want in ("thumbnail", "both") else None,
            "background": images["background"]
            if want in ("background", "both")
            else None,
        }

    async def lpr_list(self, msg: dict) -> dict:
        return await self.plates.snapshot(int(msg.get("limit") or 50))

    async def lpr_list_save(self, msg: dict) -> dict:
        entries = await self.plates.replace(msg.get("entries"))
        syncing = [
            camera
            for camera, settings in (await self.plates.cameras()).items()
            if settings.get("cameraList")
        ]
        for camera in syncing:
            self._sync_plates_later(camera)
        return {"entries": entries, "syncing": syncing}

    async def _camera_for_host(self, host: str) -> tuple[str | None, str | None]:
        now = time.monotonic()
        stale = now - self.host_cameras_at > 60
        # An unknown sender re-reads the config at most every 5 seconds.
        if (stale or host not in self.host_cameras) and now - self.host_cameras_at > 5:
            with contextlib.suppress(FrigateError, CameraError):
                raw = await (await self.api()).raw_config()
                self.host_cameras = cameras_by_host(raw)
                self.host_cameras_at = now
        return self.host_cameras.get(host, (None, None))

    async def plate_report(self, sender: str, body: Any) -> dict | None:
        """One Alarm Server packet from a camera on the LAN."""

        report = alarm_report(body)
        if report is None:
            return None
        camera, label = await self._camera_for_host(sender)
        return await self.plates.report(
            camera, label or report.get("camid") or sender, report
        )

    async def _settled_frame(
        self, api: FrigateApi, camera: str, seconds: float
    ) -> str | None:
        """A frame after the camera stopped moving; Frigate decodes at 5 fps."""

        await self.sleep(seconds)
        with contextlib.suppress(FrigateError):
            return base64.b64encode(await api.latest_jpeg(camera, 360)).decode()
        return None

    async def snapshot(self, msg: dict) -> dict:
        camera = str(msg.get("camera") or "")
        if not _CAMERA.match(camera):
            raise FrigateError("frigate_invalid_request", "攝影機名稱不正確")
        height = max(120, min(int(msg.get("height") or 360), 720))
        image = await (await self.api()).latest_jpeg(camera, height)
        return {
            "camera": camera,
            "contentType": "image/jpeg",
            "data": base64.b64encode(image).decode(),
            "capturedAt": _now(),
        }


class _MemoryStore:
    """Stands in for HA's Store where none is given (tests)."""

    def __init__(self) -> None:
        self.data: Any = None

    async def async_load(self) -> Any:
        return self.data

    async def async_save(self, data: Any) -> None:
        self.data = json.loads(json.dumps(data))


def _camera_section(raw: str, camera: str) -> dict:
    """``cameras.<camera>`` of Frigate's configuration file, or {}."""

    cameras = _yaml(raw).get("cameras")
    current = cameras.get(camera) if isinstance(cameras, dict) else None
    return current if isinstance(current, dict) else {}


def camera_label(raw: str, camera: str) -> str:
    label = _camera_section(raw, camera).get("friendly_name")
    return str(label or camera)[:60]


def cameras_by_host(raw: str) -> dict[str, tuple[str, str]]:
    """Camera IP → (Frigate camera, label), for cameras whose access is known."""

    cameras = _yaml(raw).get("cameras")
    found: dict[str, tuple[str, str]] = {}
    for name in cameras if isinstance(cameras, dict) else {}:
        with contextlib.suppress(CameraError):
            found[camera_access(raw, str(name))["host"]] = (
                str(name),
                camera_label(raw, str(name)),
            )
    return found


def normalize_mac(value: Any) -> str:
    """``6c:4c:bc:aa:c9:5e`` / ``6C-4C-…`` → ``6C4CBCAAC95E``; empty if not a MAC."""

    text = re.sub(r"[^0-9A-F]", "", str(value or "").upper())
    return text if len(text) == 12 and text != "0" * 12 else ""


def mac_label(mac: str) -> str:
    return ":".join(mac[i : i + 2] for i in range(0, 12, 2)) if mac else ""


def read_arp(path: str = "/proc/net/arp") -> dict[str, str]:
    """The hub's ARP table (IP → MAC): Linux, host network, so cameras show up."""

    table: dict[str, str] = {}
    with contextlib.suppress(OSError), open(path, encoding="ascii") as handle:
        for line in handle.read().splitlines()[1:]:
            fields = line.split()
            if len(fields) >= 4 and fields[2] != "0x0":
                mac = normalize_mac(fields[3])
                if mac:
                    table[fields[0]] = mac
    return table


def nearest_address(addresses: list[str], host: str) -> str | None:
    """The hub address the camera reaches most directly: same /24, then /16."""

    target = host.split(".")
    for width in (3, 2):
        for address in addresses:
            if address.split(".")[:width] == target[:width]:
                return address
    return addresses[0] if addresses else None


def _days(value: Any) -> int | None:
    days = value.get("days") if isinstance(value, dict) else None
    return _int(days) if days is not None else None


def camera_settings(camera: dict) -> dict:
    """The settings an installer can change, as Frigate resolved them.

    ``recordDays`` is continuous recording (``record.continuous`` from Frigate
    0.16, ``record.retain`` before); ``eventDays`` keeps alerts and detections.
    """

    record = camera.get("record") if isinstance(camera.get("record"), dict) else {}
    detect = camera.get("detect") if isinstance(camera.get("detect"), dict) else {}
    objects = camera.get("objects") if isinstance(camera.get("objects"), dict) else {}
    alerts = record.get("alerts") if isinstance(record.get("alerts"), dict) else {}
    track = objects.get("track")
    return {
        "record": bool(record.get("enabled")),
        "detect": bool(detect.get("enabled")),
        "recordDays": _days(record.get("continuous", record.get("retain"))),
        "eventDays": _days(alerts.get("retain")),
        "objects": [str(o) for o in track] if isinstance(track, list) else None,
    }


def settings_request(msg: dict) -> dict:
    """The settings a ``configure`` request changes; at least one."""

    changes: dict[str, Any] = {}
    for key in ("record", "detect"):
        if isinstance(msg.get(key), bool):
            changes[key] = msg[key]
    for key in ("recordDays", "eventDays"):
        if msg.get(key) is not None:
            days = _int(msg[key])
            if days is None or not 0 <= days <= MAX_RETAIN_DAYS:
                raise FrigateError(
                    "frigate_invalid_request", f"保存天數需為 0–{MAX_RETAIN_DAYS} 天"
                )
            changes[key] = days
    if msg.get("objects") is not None:
        objects = list(dict.fromkeys(str(o) for o in msg["objects"]))
        if not objects or any(o not in TRACKABLE_OBJECTS for o in objects):
            raise FrigateError("frigate_invalid_request", "請至少選擇一種偵測物件")
        changes["objects"] = objects
    if msg.get("name") is not None:
        # The display name (``friendly_name``), by the rules ``add`` uses.
        label = re.sub(r"\s+", " ", str(msg["name"])).strip()
        if not label or len(label) > 60 or any(ord(ch) < 32 for ch in label):
            raise FrigateError("frigate_invalid_request", "請輸入 1–60 字的攝影機名稱")
        changes["name"] = label
    if not changes:
        raise FrigateError("frigate_invalid_request", "沒有要變更的設定")
    return changes


def settings_patch(camera: dict, changes: dict) -> dict:
    """``cameras.<name>`` sections for ``/api/config/set``, keyed by update topic."""

    record = camera.get("record") if isinstance(camera.get("record"), dict) else {}
    sections: dict[str, dict] = {}
    patch: dict[str, Any] = {}
    if "record" in changes:
        patch["enabled"] = changes["record"]
    if "recordDays" in changes:
        # Frigate 0.16 renamed record.retain to record.continuous.
        legacy = "retain" in record and "continuous" not in record
        key = "retain" if legacy else "continuous"
        patch[key] = {"days": changes["recordDays"]}
    if "eventDays" in changes:
        for review in ("alerts", "detections"):
            patch[review] = {"retain": {"days": changes["eventDays"]}}
    if patch:
        sections["record"] = patch
    if "detect" in changes:
        sections["detect"] = {"enabled": changes["detect"]}
    if "objects" in changes:
        sections["objects"] = {"track": changes["objects"]}
    return sections


# 攝影機設定 in backups (camera_backup.py) -----------------------------------

CAMERA_BACKUP_VERSION = 1
# What the hub itself writes for a camera (camera_config, settings_patch): all
# a restored camera keeps when Frigate refuses it as it was saved.
_CORE_CAMERA_KEYS: dict[str, tuple[str, ...] | None] = {
    "enabled": None,
    "friendly_name": None,
    "ffmpeg": ("inputs", "hwaccel_args"),
    "detect": ("enabled", "fps", "width", "height"),
    "record": ("enabled", "continuous", "motion", "retain", "alerts", "detections"),
    "live": ("streams",),
    "onvif": ("host", "port", "user", "password"),
    "objects": ("track",),
}
_CORE_INPUT_KEYS = ("path", "roles", "input_args")


def _section(value: Any) -> dict:
    return value if isinstance(value, dict) else {}


def _plain(value: Any) -> Any:
    """JSON types only (HA's storage), keys as text."""

    return json.loads(json.dumps(value, default=str))


def camera_backup_sections(raw: dict) -> dict:
    """The camera part of Frigate's configuration file, as a backup keeps it.

    Its cameras (not Frigate's sample camera), their go2rtc restreams and
    Frigate's camera groups; recordings are never part of a backup.
    """

    cameras = {
        str(name): camera
        for name, camera in _section(raw.get("cameras")).items()
        if isinstance(camera, dict) and not is_placeholder(str(name), camera)
    }
    return _plain(
        {
            "cameras": cameras,
            "streams": _section(_section(raw.get("go2rtc")).get("streams")),
            "groups": _section(raw.get("camera_groups")),
        }
    )


def _continuous(resolved: dict) -> bool:
    """Whether this Frigate keeps recordings as ``continuous`` and ``motion``.

    Frigate 0.16 replaced ``record.retain`` (see ``settings_patch``); its
    resolved configuration names the keys the running version takes.
    """

    record = _section(resolved.get("record"))
    return not ("retain" in record and "continuous" not in record)


def adapt_camera(
    camera: dict, *, continuous: bool, decoding: str | None = None
) -> dict:
    """A backup's camera in the words of the Frigate it goes back into.

    Frigate refuses keys it does not know. Recording retention follows
    Frigate's own migration (``frigate/util/config.py``): ``retain`` kept
    everything (``mode: all``) or motion only; ``live.stream_name`` became
    ``live.streams``. ``decoding`` is who decides about it from now on, None
    when nothing changed (see the module docstring).
    """

    camera = copy.deepcopy(camera)
    ffmpeg = camera.get("ffmpeg")
    if isinstance(ffmpeg, dict):
        if decoding == "hub":
            ffmpeg.setdefault("hwaccel_args", [])
        elif decoding == "nvr" and ffmpeg.get("hwaccel_args") == []:
            del ffmpeg["hwaccel_args"]
    record = camera.get("record")
    if isinstance(record, dict):
        if continuous and "retain" in record:
            retain = _section(record.pop("retain"))
            if days := retain.get("days"):
                key = "continuous" if retain.get("mode", "all") == "all" else "motion"
                record.setdefault(key, {"days": days})
        elif not continuous and ("continuous" in record or "motion" in record):
            kept = _section(record.pop("continuous", None)).get("days")
            motion = _section(record.pop("motion", None)).get("days")
            if kept:
                record["retain"] = {"days": kept, "mode": "all"}
            elif motion:
                record["retain"] = {"days": motion, "mode": "motion"}
    live = camera.get("live")
    if isinstance(live, dict) and "stream_name" in live:
        name = live.pop("stream_name")
        live.setdefault("streams", {name: name})
    return camera


def trim_camera(camera: dict) -> dict:
    """Only what the hub itself writes for a camera (``_CORE_CAMERA_KEYS``)."""

    trimmed: dict[str, Any] = {}
    for key, fields in _CORE_CAMERA_KEYS.items():
        if key not in camera:
            continue
        value = camera[key]
        if fields is None or not isinstance(value, dict):
            trimmed[key] = copy.deepcopy(value)
            continue
        section = {f: copy.deepcopy(value[f]) for f in fields if f in value}
        if key == "ffmpeg" and isinstance(section.get("inputs"), list):
            section["inputs"] = [
                {k: item[k] for k in _CORE_INPUT_KEYS if k in item}
                for item in section["inputs"]
                if isinstance(item, dict)
            ]
        if section:
            trimmed[key] = section
    return trimmed


def restored_config(
    live: dict, saved: dict, *, continuous: bool, decoding: str, trim: bool = False
) -> dict:
    """Frigate's configuration file with a backup's cameras instead of its own.

    The rest (detectors, MQTT, go2rtc's other settings, ``version``) stays as
    this hub's Frigate has it. ``trim`` keeps only what the hub itself writes
    for a camera, and no camera groups.
    """

    config = copy.deepcopy(live)
    config["cameras"] = {}
    # Under "hub" an empty list is the hub's own (backups of 0.1.76 and older do
    # not say it), and a REXLiTE NVR has cameras without one under both.
    if decoding == "nvr":
        changed = saved.get("decoding") != "nvr"
    else:
        changed = is_rexlite_nvr(str(saved.get("frigate") or ""))
    for name, camera in _section(saved.get("cameras")).items():
        if isinstance(camera, dict):
            block = adapt_camera(
                camera, continuous=continuous, decoding=decoding if changed else None
            )
            config["cameras"][name] = trim_camera(block) if trim else block
    go2rtc = dict(_section(config.get("go2rtc")))
    go2rtc.pop("streams", None)
    if streams := _section(saved.get("streams")):
        go2rtc["streams"] = copy.deepcopy(streams)
    if go2rtc:
        config["go2rtc"] = go2rtc
    else:
        config.pop("go2rtc", None)
    config.pop("camera_groups", None)
    if not trim and (groups := _section(saved.get("groups"))):
        config["camera_groups"] = copy.deepcopy(groups)
    return config


def restore_changes(live: dict, target: dict) -> dict:
    """The cameras a restore adds, removes and changes; ``same`` when nothing.

    Frigate's sample camera is no camera of the site: it goes along with a
    restore that writes anything, and alone it is no change.
    """

    def part(config: dict) -> tuple[dict, dict, Any]:
        plain = _plain(config)
        return (
            _section(plain.get("cameras")),
            _section(_section(plain.get("go2rtc")).get("streams")),
            plain.get("camera_groups"),
        )

    before, after = part(live), part(target)
    changes: dict[str, Any] = {
        "added": [name for name in after[0] if name not in before[0]],
        "removed": [
            name
            for name, camera in before[0].items()
            if name not in after[0] and not is_placeholder(name, _section(camera))
        ],
        "changed": [
            name
            for name in after[0]
            if name in before[0] and before[0][name] != after[0][name]
        ],
    }
    changes["same"] = not any(changes.values()) and before[1:] == after[1:]
    return changes


def staged_config(target: dict, live: dict, draining: Iterable[str]) -> dict:
    """``target`` with the cameras about to go still in it, switched off."""

    config = copy.deepcopy(target)
    cameras = config.setdefault("cameras", {})
    for name in draining:
        camera = copy.deepcopy(_section(_section(live.get("cameras")).get(name)))
        camera["enabled"] = False
        camera["record"] = {**_section(camera.get("record")), "enabled": False}
        cameras[name] = camera
    return config


def _first_source(source: Any) -> str | None:
    """A go2rtc stream's first source (the configuration may list several)."""

    first = source[0] if isinstance(source, list) and source else source
    return first if isinstance(first, str) and first else None


def _dump_yaml(config: dict) -> str:
    import yaml

    return yaml.safe_dump(
        config, sort_keys=False, allow_unicode=True, default_flow_style=False
    )


def backchannel(stream: Any) -> bool | None:
    """Whether a go2rtc stream's camera takes sound (its audio backchannel).

    A connected producer lists its medias as "kind, direction, codecs"; the
    camera's ONVIF backchannel is the audio it lists as ``sendonly``. None
    when no producer is connected, so go2rtc knows nothing yet.
    """

    medias: list[str] = []
    producers = stream.get("producers") if isinstance(stream, dict) else None
    for producer in producers if isinstance(producers, list) else []:
        listed = producer.get("medias") if isinstance(producer, dict) else None
        if isinstance(listed, list):
            medias += [str(media).replace(" ", "") for media in listed]
    if not medias:
        return None
    return any(media.startswith("audio,sendonly") for media in medias)


def accepts_audio(answer: str) -> bool:
    """Whether go2rtc's answer takes the browser's microphone at all.

    go2rtc answers that way whenever the browser offers its microphone,
    backchannel or not, so this is only the fallback for when go2rtc cannot
    list the camera's medias (see ``backchannel``).
    """

    sections = answer.split("\nm=")
    for section in sections[1:]:
        if section.startswith("audio") and re.search(
            r"^a=(recvonly|sendrecv)\r?$", section, re.MULTILINE
        ):
            return True
    return False


def pick_streams(streams: list[dict]) -> tuple[dict | None, dict | None]:
    """Record the largest working stream; detect on a smaller one."""

    usable = [s for s in streams if s["ok"]]
    if not usable:
        return None, None

    def area(stream: dict) -> int:
        return (stream.get("width") or 0) * (stream.get("height") or 0)

    def recordable(stream: dict) -> bool:
        return not stream.get("codec") or stream["codec"] in SUPPORTED_CODECS

    # A stable sort keeps the camera's own order (main stream first) for
    # streams of equal or unknown size.
    ordered = sorted(usable, key=area, reverse=True)
    main = next((s for s in ordered if recordable(s)), ordered[0])
    rest = [s for s in ordered if s is not main]
    rest = [s for s in rest if recordable(s)] or rest
    if not rest:
        return main, None
    smaller = [s for s in rest if area(s) < area(main)]
    adequate = [s for s in smaller if (s.get("width") or 0) >= 640]
    if adequate:
        return main, adequate[-1]  # the smallest that still detects well
    if smaller:
        return main, smaller[0]  # the largest of the tiny ones
    return main, rest[0]


def _hints(vendor: str | None, onvif: dict, streams: list[dict]) -> list[str]:
    hints: list[str] = []
    if vendor == TPLINK:
        hints.append("TP-Link：Tapo 請使用 App「進階設定 → 攝影機帳號」建立的帳密")
    if not onvif.get("ok") and not any(s["ok"] for s in streams):
        hints.append("找不到可用串流，可改用完整 RTSP 網址")
    if any(
        s["ok"] and s.get("codec") and s["codec"] not in SUPPORTED_CODECS
        for s in streams
    ):
        hints.append("Frigate 錄影需要 H.264 或 H.265 串流")
    return hints


async def _async_value(value: Any) -> Any:
    return value


def register_frigate_bridge(hass: Any) -> FrigateBridge:
    """Register admin-only ``rexlite/frigate/*`` commands once per HA instance."""

    import voluptuous as vol
    from homeassistant.components import websocket_api
    from homeassistant.helpers.aiohttp_client import async_get_clientsession
    from homeassistant.helpers.storage import Store

    from .const import INTEGRATION_VERSION

    if DATA_KEY in hass.data:
        return hass.data[DATA_KEY]

    async def interfaces() -> list[str]:
        """Every LAN IPv4 address, so cameras on a second NIC are found too.

        HA's own network settings may enable only the default adapter; camera
        VLANs are usually on another one, so Docker bridges are the only skip.
        """

        network = _component("network")
        addresses: list[str] = []
        for adapter in await network.async_get_adapters(hass):
            name = str(adapter.get("name") or "")
            if name.startswith(("docker", "br-", "veth", "hassio", "lo")):
                continue
            for ipv4 in adapter.get("ipv4") or []:
                with contextlib.suppress(CameraError):
                    addresses.append(camera_host(ipv4.get("address")))
        return addresses

    bridge = hass.data[DATA_KEY] = FrigateBridge(
        store=Store(hass, 1, STORE_KEY, private=True),
        session=async_get_clientsession(hass),
        create_task=lambda coro, name: hass.async_create_background_task(coro, name),
        interfaces=interfaces,
        integration_version=INTEGRATION_VERSION,
        time_zone=lambda: hass.config.time_zone,
        plate_store=Store(hass, 1, PLATE_STORE_KEY, private=True),
        fire_event=lambda data: hass.bus.async_fire(PLATE_EVENT, data),
        http_port=lambda: int(
            getattr(getattr(hass, "http", None), "server_port", None) or 8123
        ),
        arp_table=lambda: hass.async_add_executor_job(read_arp),
    )

    from datetime import timedelta

    from homeassistant.helpers.event import async_track_time_interval

    async def check_capture(_now: Any) -> None:
        try:
            await bridge.check_capture()
        except Exception:  # noqa: BLE001 - the next minute tries again
            _LOGGER.exception("Frigate capture check failed")
        try:
            await bridge.hand_over_decoding()
        except Exception:  # noqa: BLE001 - tried again after a while
            _LOGGER.warning("Cameras still decode on the CPU", exc_info=True)
        await bridge.prune_playbacks()

    async_track_time_interval(
        hass,
        check_capture,
        timedelta(seconds=CAPTURE_CHECK_SECONDS),
        name="REXLiTE Frigate capture check",
        cancel_on_shutdown=True,
    )

    def handler(name: str, schema: dict, run: Callable):
        @websocket_api.websocket_command(
            {vol.Required("type"): f"rexlite/frigate/{name}", **schema}
        )
        @websocket_api.require_admin
        @websocket_api.async_response
        async def command(hass: Any, connection: Any, msg: dict) -> None:
            try:
                result = await run(msg)
            except (FrigateError, CameraError) as err:
                connection.send_error(msg["id"], err.code, err.message)
            except Exception:  # noqa: BLE001 - never break the admin websocket
                connection.send_error(
                    msg["id"], "frigate_failed", "攝影機操作失敗，請重新整理狀態"
                )
            else:
                connection.send_result(msg["id"], result)

        return command

    text = vol.All(str, vol.Length(max=512))
    host = vol.All(str, vol.Length(min=7, max=15))
    port = vol.All(vol.Coerce(int), vol.Range(min=1, max=65535))
    size = vol.Any(None, vol.All(vol.Coerce(int), vol.Range(min=16, max=8192)))
    uri = vol.All(str, vol.Length(min=8, max=1024))
    operation = vol.All(str, vol.Length(min=36, max=36))
    camera = vol.All(str, vol.Match(_CAMERA))
    days = vol.All(vol.Coerce(int), vol.Range(min=0, max=MAX_RETAIN_DAYS))
    epoch = vol.All(vol.Coerce(int), vol.Range(min=0, max=4_102_444_800))
    file_id = vol.All(str, vol.Length(min=1, max=64), vol.Match(r"^[A-Za-z0-9_-]+$"))
    commands = (
        handler("status", {}, lambda msg: bridge.status()),
        handler(
            "discover",
            {
                vol.Optional("seconds", default=3): vol.All(
                    vol.Coerce(float), vol.Range(min=1, max=8)
                )
            },
            bridge.discover,
        ),
        handler(
            "probe",
            {
                vol.Required("host"): host,
                vol.Optional("port"): port,
                vol.Optional("username", default=""): text,
                vol.Optional("password", default=""): text,
                vol.Optional("rtspUrl", default=""): vol.All(str, vol.Length(max=1024)),
                vol.Optional("hint", default=""): vol.All(str, vol.Length(max=120)),
            },
            bridge.probe,
        ),
        handler(
            "activate",
            {
                vol.Required("host"): host,
                vol.Optional("port"): port,
                vol.Required("password"): vol.All(str, vol.Length(min=10, max=32)),
            },
            bridge.activate,
        ),
        handler(
            "add",
            {
                vol.Required("operationId"): operation,
                vol.Required("name"): vol.All(str, vol.Length(min=1, max=60)),
                vol.Required("host"): host,
                vol.Required("main"): uri,
                vol.Optional("sub"): vol.Any(None, uri),
                vol.Optional("username", default=""): text,
                vol.Optional("password", default=""): text,
                vol.Optional("mainWidth"): size,
                vol.Optional("mainHeight"): size,
                vol.Optional("subWidth"): size,
                vol.Optional("subHeight"): size,
                vol.Optional("record", default=True): bool,
                vol.Optional("detect", default=True): bool,
                vol.Optional("ptz", default=False): bool,
                vol.Optional("onvifPort"): port,
            },
            bridge.start_add,
        ),
        handler(
            "job",
            {vol.Required("jobId"): operation},
            lambda msg: _async_value(bridge.job(msg["jobId"])),
        ),
        handler(
            "remove",
            {vol.Required("operationId"): operation, vol.Required("camera"): camera},
            bridge.start_remove,
        ),
        handler(
            "configure",
            {
                vol.Required("operationId"): operation,
                vol.Required("camera"): camera,
                vol.Optional("record"): bool,
                vol.Optional("detect"): bool,
                vol.Optional("recordDays"): days,
                vol.Optional("eventDays"): days,
                vol.Optional("objects"): vol.All(
                    [vol.In(TRACKABLE_OBJECTS)],
                    vol.Length(min=1, max=len(TRACKABLE_OBJECTS)),
                ),
                # The display name; settings_request normalises and checks it.
                vol.Optional("name"): str,
            },
            bridge.start_configure,
        ),
        handler("camera_info", {vol.Required("camera"): camera}, bridge.camera_info),
        handler(
            "webrtc",
            {
                vol.Required("camera"): camera,
                vol.Required("offer"): vol.All(str, vol.Length(min=10, max=20000)),
                vol.Optional("quality", default="sub"): vol.In(("main", "sub")),
                vol.Optional("talk", default=False): bool,
            },
            bridge.webrtc,
        ),
        handler(
            "recordings",
            {
                vol.Required("camera"): camera,
                vol.Required("start"): epoch,
                vol.Required("end"): epoch,
            },
            bridge.recordings,
        ),
        handler(
            "playback",
            {
                vol.Required("camera"): camera,
                vol.Required("offer"): vol.All(str, vol.Length(min=10, max=20000)),
                vol.Required("start"): epoch,
                vol.Optional("end"): epoch,
            },
            bridge.playback,
        ),
        handler(
            "camera_control",
            {
                vol.Required("camera"): camera,
                vol.Required("op"): vol.In(
                    (
                        "move",
                        "stop",
                        "goto",
                        "save_preset",
                        "remove_preset",
                        "image",
                        "clock",
                        "quality",
                    )
                ),
                vol.Optional("direction"): vol.In(tuple(DIRECTIONS)),
                vol.Optional("speed", default=0.5): vol.All(
                    vol.Coerce(float), vol.Range(min=0.1, max=1)
                ),
                vol.Optional("seconds", default=0.5): vol.All(
                    vol.Coerce(float), vol.Range(min=0.1, max=2)
                ),
                # A live view already shows the move: no frame through the cloud.
                vol.Optional("snapshot", default=True): bool,
                vol.Optional("token"): vol.All(str, vol.Length(min=1, max=64)),
                vol.Optional("name"): vol.All(str, vol.Length(min=1, max=40)),
                vol.Optional("image"): {
                    vol.Optional(key): vol.All(
                        vol.Coerce(float), vol.Range(min=-1000, max=1000)
                    )
                    for key in ("brightness", "saturation", "contrast", "sharpness")
                }
                | {vol.Optional("irCut"): vol.In(IR_CUT_MODES)},
                vol.Optional("profile"): vol.All(str, vol.Length(min=1, max=64)),
                vol.Optional("quality"): {
                    vol.Optional(key): vol.All(
                        vol.Coerce(int), vol.Range(min=1, max=100000)
                    )
                    for key in ("width", "height", "fps", "bitrate")
                },
                vol.Optional("ntp"): bool,
                vol.Optional("server"): vol.All(
                    str, vol.Length(min=1, max=253), vol.Match(r"^[A-Za-z0-9.-]+$")
                ),
            },
            bridge.camera_control,
        ),
        handler(
            "snapshot",
            {
                vol.Required("camera"): camera,
                vol.Optional("height", default=360): vol.All(
                    vol.Coerce(int), vol.Range(min=120, max=720)
                ),
            },
            bridge.snapshot,
        ),
        handler("vigi_info", {vol.Required("camera"): camera}, bridge.vigi_info),
        handler(
            "vigi_control",
            {
                vol.Required("camera"): camera,
                vol.Required("op"): vol.In(
                    ("gate", "auto_gate", "lpr_trigger", "day_night", "video_code")
                ),
                vol.Optional("enabled"): bool,
                vol.Optional("video"): bool,
                vol.Optional("alarm"): bool,
                vol.Optional("mode"): vol.In(DAY_NIGHT_MODES),
                vol.Optional("main"): vol.In(VIDEO_CODES),
                vol.Optional("sub"): vol.In(VIDEO_CODES),
            },
            bridge.vigi_control,
        ),
        handler("vigi_setup", {vol.Required("camera"): camera}, bridge.vigi_setup),
        handler(
            "lpr_records",
            {
                vol.Required("camera"): camera,
                vol.Optional("start"): epoch,
                vol.Optional("end"): epoch,
                vol.Optional("page", default=1): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=10000)
                ),
                vol.Optional("perPage", default=20): vol.All(
                    vol.Coerce(int), vol.Range(min=1, max=50)
                ),
                vol.Optional("plate", default=""): vol.All(str, vol.Length(max=20)),
            },
            bridge.lpr_records,
        ),
        handler(
            "lpr_image",
            {
                vol.Required("camera"): camera,
                vol.Required("time"): epoch,
                vol.Optional("thumbId"): vol.Any(None, file_id),
                vol.Optional("backgroundId"): vol.Any(None, file_id),
                vol.Optional("which", default="thumbnail"): vol.In(
                    ("thumbnail", "background", "both")
                ),
            },
            bridge.lpr_image,
        ),
        handler(
            "vigi_password",
            {
                vol.Exclusive("camera", "target"): camera,
                vol.Exclusive("host", "target"): host,
            },
            bridge.vigi_password,
        ),
        handler(
            "lpr_list",
            {
                vol.Optional("limit", default=50): vol.All(
                    vol.Coerce(int), vol.Range(min=0, max=200)
                )
            },
            bridge.lpr_list,
        ),
        handler(
            "lpr_list_save",
            {vol.Required("entries"): vol.All(list, vol.Length(max=2000))},
            bridge.lpr_list_save,
        ),
    )
    for command in commands:
        websocket_api.async_register_command(hass, command)
    return bridge


async def async_register_plate_webhook(hass: Any, bridge: FrigateBridge) -> None:
    """The LAN-only webhook a license plate camera's Alarm Server posts to."""

    import logging

    from aiohttp import web
    from homeassistant.components import webhook

    from .const import DOMAIN

    logger = logging.getLogger(__name__)

    async def handle(hass: Any, webhook_id: str, request: Any) -> Any:
        try:
            body = await request.json()
        except ValueError:
            return web.Response(status=400)
        try:
            await bridge.plate_report(str(request.remote or ""), body)
        except Exception:  # noqa: BLE001 - the camera only needs its 200
            logger.exception("License plate report failed")
        return web.Response(status=200)

    webhook.async_register(
        hass,
        DOMAIN,
        "REXLiTE 車牌辨識",
        await bridge.plates.webhook_id(),
        handle,
        local_only=True,
        allowed_methods=["POST"],
    )
