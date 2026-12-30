# Frigate 攝影機橋接

運營平台「部署設定 → 攝影機 → ＋」與 MAX'Is Tool App「攝影機配對」使用的主機端指令：把 IP 攝影機加入與 HA 同一台主機上的 Frigate。全部為管理員 WebSocket 指令，經 HA MCP → Go core → tunnel 呼叫；本套件不開放任何新連接埠。

## 連線

- Frigate 內部 API：依序嘗試 `http://127.0.0.1:5050`（IPC 安裝器的 `5050:5000`）、`http://127.0.0.1:5000`。HA 以 host 網路執行，所以可直接連到 Frigate 發佈的連接埠。
- go2rtc：`http://127.0.0.1:1984`。連不上時改由 Frigate 直接讀攝影機（不建 restream）。
- 攝影機只接受 RFC1918 IPv4；串流網址必須指向同一台攝影機，不得含帳密。

## 指令

| type | 參數 | 回傳 |
| --- | --- | --- |
| `rexlite/frigate/status` | – | `frigate`（reachable、version、uptime、restream）、`cameras`（camera、label、host、enabled、record、detect、recordDays、eventDays、objects、ptz、fps、online、managed、placeholder）、`job` |
| `rexlite/frigate/discover` | `seconds`（1–8，預設 3） | `cameras`（host、port、name、hardware、vendor、configured、uninitialized）。在每個區網介面送 ONVIF WS-Discovery；只收宣告 `NetworkVideoTransmitter` 或 ONVIF scope 的回應（排除 Windows／NAS 的 WSD :5357） |
| `rexlite/frigate/probe` | `host`、`port`、`username`、`password`、`rtspUrl`、`hint` | `device`、`vendor`、`onvif`、`streams`（uri、codec、width、height、ok、error）、`main`、`sub`、`existing`、`suggestedName`、`hints` |
| `rexlite/frigate/activate` | `host`、`port`（ONVIF，預設 80）、`password`（9–32 字元） | `host`、`username`（`admin`）、`activated`、`clock`（時鐘有沒有寫成）、`zone`（0.1.72：攝影機的本地時間是否在主機的時區，`true`／`false`／`null` 無法確認／`"page"` 改由攝影機網頁寫入） |
| `rexlite/frigate/add` | `operationId`（UUID v4）、`name`、`host`、`main`、`sub`、帳密、`mainWidth/Height`、`subWidth/Height`、`record`、`detect`、`ptz`、`onvifPort` | 背景工作 |
| `rexlite/frigate/job` | `jobId` | 背景工作 |
| `rexlite/frigate/remove` | `operationId`、`camera` | 背景工作 |
| `rexlite/frigate/camera_info` | `camera` | 攝影機本身的設定（ONVIF）：`host`、`port`、`ptz`（`presets`、`panTilt`、`zoom`、`reported`）、`image`（brightness、saturation、contrast、sharpness 的 value／min／max，`irCut`）、`clock`（ntp、server、timeZone、cameraTime、driftSeconds；0.1.72 起另有 localTime、zoneOffsetMinutes、hubOffsetMinutes，見「時鐘與時區」）、`speaker`（0.1.70 起一律 `null`：能不能通話在按「通話」時由 webrtc 的 `talk` 回答）；不支援的區段為 `null`。也把串流名稱對成目前尺寸（見「串流名稱」） |
| `rexlite/frigate/webrtc` | `camera`、`offer`（瀏覽器 SDP，含全部 ICE candidates）、`quality`（`main`／`sub`，預設 `sub`）、`talk` | `answer`（go2rtc SDP）、`quality`、`qualities`、`talk`（攝影機有語音回傳通道，收得到麥克風聲音） |
| `rexlite/frigate/recordings` | `camera`、`start`、`end`（Unix 秒，最多 2 天） | `record`（攝影機目前是否錄影）、`periods`（有錄影的時段 start／end；相隔 5 秒內併成一段）、`events`（Frigate 的警報／偵測：start、end（進行中為 `null`）、severity `alert`／`detection`、objects；最多 200 筆）、`days`（有錄影的日期，主機時區，新到舊） |
| `rexlite/frigate/playback` | `camera`、`offer`（瀏覽器 SDP，同 `webrtc`）、`start`（想看的時間）、`end`（選填，最多 `start` 後 1 小時） | `answer`、`start`（實際開始的時間：含 `start` 那段錄影的開頭）、`end`、`timeline`（`at`、`start`、`end`：回放第 p 秒是 `start + p − at`） |
| `rexlite/frigate/camera_control` | `camera`、`op`（`move`、`stop`、`goto`、`save_preset`、`remove_preset`、`image`、`clock`、`quality`），依 op：`profile`、`quality`（width、height、fps、bitrate）、`direction`（up／down／left／right／zoom_in／zoom_out）、`speed`（0.1–1）、`seconds`（0.1–2）、`token`、`name`、`image`、`ntp`、`server` | 更新後的區段；`move`／`goto` 附一張移動後的畫面（base64 JPEG）；`quality` 另回 `liveStreams`（改名後的串流名稱，有改才回）、`restarting`（偵測尺寸跟著改，Frigate 背景重啟中） |
| `rexlite/frigate/configure` | `operationId`、`camera`，以及至少一項：`record`、`detect`、`recordDays`、`eventDays`（0–365）、`objects`（`person`、`car`、`motorcycle`、`bicycle`、`dog`、`cat`，至少一項）、`name`（顯示名稱，1–60 字；`bridgeVersion` 2 起） | 背景工作 |
| `rexlite/frigate/snapshot` | `camera`、`height`（120–720） | base64 JPEG |
| `rexlite/frigate/vigi_password` | `camera` 或 `host` | `host`、`username`、`password`、`source`（activate／add／frigate）、`at`；只給管理員查看，例如登入攝影機網頁 |
| `rexlite/frigate/vigi_info` | `camera` | VIGI OpenAPI：`openapi`（state `ok`／`off`／`auth_failed`／`locked`／`unreachable`／`error`、port、message）、`device`（model、alias、firmware、hardware、mac）、`vigi`、`lpr`、`dayNight`、`video`（main、sub）、`sdCard`（status、total、free、loop）、`plates`（LPR 機型：autoGate、trigger、cameraGate、cameraList、listSync、setupAt、`alarmServer` 的 host、port、path、protocol、lastContact）；不支援的區段為 `null` |
| `rexlite/frigate/vigi_control` | `camera`、`op`（`gate`、`auto_gate`、`lpr_trigger`、`day_night`、`video_code`），依 op：`enabled`、`video`、`alarm`、`mode`（auto／day／night）、`main`／`sub`（H264、H265、H264+、H265+） | 更新後的區段 |
| `rexlite/frigate/vigi_setup` | `camera` | 一鍵設定（攝影機網頁 API）：`model`、`lpr`、`steps`（id `login`、`openapi`，LPR 機型再加 `recognition`、`alarm`、`gate`、`list`；state `ok`／`failed`／`running`、message）、`merged`（從攝影機併入平台名單的筆數）、`plates` |
| `rexlite/frigate/lpr_records` | `camera`、`start`、`end`（Unix 秒，最多 31 天，預設最近 24 小時）、`page`、`perPage`（1–50）、`plate` | `total`、`page`、`records`（time、plate、cameraList、eventType、thumbId、thumbSize、backgroundId、backgroundSize、device） |
| `rexlite/frigate/lpr_image` | `camera`、`time`、`thumbId`、`backgroundId`、`which`（thumbnail／background／both） | base64 JPEG：`thumbnail`、`background`（沒要求的為 `null`） |
| `rexlite/frigate/lpr_list` | `limit`（0–200，預設 50） | `entries`、`log`（新到舊）、`cameras`（各攝影機 autoGate、trigger、cameraGate、cameraList、listSync、setupAt） |
| `rexlite/frigate/lpr_list_save` | `entries`（plate、kind `allow`／`block`、name、from、until、enabled；最多 2000 筆） | 整理後的 `entries`；`syncing`：背景同步到哪些攝影機 |

### probe

1. ONVIF：先試輸入的埠，再試 2020（Tapo、VIGI Wi-Fi）、80、8000、8899。以攝影機自己的時鐘簽 WS-Security（時間錯誤的攝影機也能驗證），必要時改用 HTTP Digest。取得型號、各 Media Profile 的 RTSP 網址（主機改為實際連線的 IP）。
2. 每條串流以 RTSP DESCRIBE 驗證：在同一條連線回應 Digest 挑戰（gortsplib 類攝影機的 nonce 綁連線）；攝影機回覆後即斷線時，換新連線重送。
3. ONVIF 不可用時，依廠牌試常見路徑（TP-Link `/stream1`、`/stream2` 優先，再試 Hikvision、Dahua、Reolink）。
4. ONVIF 沒提供解析度時，請 Frigate 的 `/api/ffprobe` 補上。
5. 錄影選最大的 H.264／H.265 串流，偵測選寬度 ≥ 640 的最小串流。

### activate（VIGI 開通）

全新或重置的 TP-Link VIGI 攝影機會回應 ONVIF 搜尋，但在網頁設定 `admin` 密碼前拒絕所有登入。中樞代替攝影機網頁送出同樣的匿名請求，安裝人員不必開攝影機網頁：

1. 偵測：`POST https://IP/` `{"method":"do","user_management":{"get_encrypt_info":null}}`，`data.code` 為 `-40405` 即未開通。網頁 API 沒有回應開通狀態時（InSight 機型），改問官方 OpenAPI 初始化：`POST https://IP/openapi/initialize` `{"method":"getEncrptInfo"}` 有回傳 `result.encryptInfo.rsakey` 即未開通（只在設定第一組密碼前開放）。`discover` 只對未加入的 TP-Link 攝影機查詢並標 `uninitialized`；`probe` 帳密錯誤時也會查，未開通回 `camera_uninitialized`。攝影機 HTTPS 偶爾斷線，查詢失敗會重試一次。
2. 開通：有 OpenAPI 初始化時先用它：以攝影機回傳的 RSA 公鑰（SubjectPublicKeyInfo，PKCS#1 v1.5）加密密碼，`{"method":"setPassword","params":{"encrypted_password":…}}`。沒有或失敗、且網頁 API 顯示未開通時，改用網頁的 `{"method":"do","set_password":{…}}`：`username` 為 `admin`，`ciphertext` 是以攝影機網頁內建 RSA 公鑰加密後 base64、URL 編碼的密碼；預設三個安全問題、答案留空，語言設繁體中文（攝影機支援時）。回傳 `method`（`openapi`／`web`）。
3. 時鐘：以 ONVIF `SetSystemDateAndTime` 寫入中樞時間與時區（`Asia/Taipei` → `UTC-8`），取代攝影機網頁的國家／時區欄位。0.1.72 起寫完會讀回攝影機的本地時間，沒跟上就換寫法，ONVIF 都寫不進去時改由攝影機網頁寫入（見「時鐘與時區」）；結果在回傳的 `zone`。
4. 記住：開通成功的密碼記在中樞（見「記住攝影機密碼」），接著的 `probe`／`add` 不必再帶密碼。

密碼規則同時符合兩種方式：10–32 個可列印字元，含大寫、小寫、數字、符號，不可有 2 個相同的連續字元或 3 個連續字元（`abc`、`123`），不可含 `admin`；不符時不送出（`camera_weak_password`）。2026-10-23 以 VIGI C540V（韌體 2.2.0）實測網頁方式：開通、時區、ONVIF 與 RTSP 主／子串流皆正常；OpenAPI 初始化依官方文件實作，尚未以實機測試。

### add

`streams`（DESCRIBE）→ `configure`（go2rtc restream、`PUT /api/config/set`）→ `restart`（`POST /api/restart`；REXLiTE NVR 不必重新啟動時沒有這個階段）→ `verify`（`camera_fps > 0`）。失敗時 `rollback`。同一 `operationId` 重送回傳同一工作；同時只執行一個（`frigate_busy`）。HA 重新啟動時執行中的工作標為 `interrupted`。

- Frigate 範例攝影機 `name_of_your_camera`（路徑 `rtsp://10.0.10.10:554/rtsp`）會一併移除。
- REXLiTE NVR 自己決定用顯示卡或 CPU 解碼，見「REXLiTE NVR」。其他 Frigate 的偵測串流一律以軟體解碼（`ffmpeg.hwaccel_args: []`）：Frigate 預設 `auto` 在 Intel 主機會選 VAAPI；2026-10-23 Nick 林口設備的 VIGI C540V 子串流每 30–40 秒解碼失敗一次（`Failed to sync surface`），ffmpeg 重開約 300 次後 Frigate 檔案描述元用盡、看門狗執行緒停止，攝影機一直沒有畫面（平台顯示離線），重開攝影機也不會恢復。偵測串流小、5 fps，軟體解碼負擔很小。要寫 `[]` 而不是 `""`：空字串會讓 `/api/config/set` 刪掉這個鍵，又回到 `auto`。
- go2rtc 串流網址的帳密以百分比編碼；Frigate 自己的 ffmpeg／ffprobe 路徑（無 go2rtc 時）用原始帳密，因為 Frigate 會再編碼一次。
- 帳密只寫入主機上的 Frigate 設定；不寫入 HA 儲存、工作紀錄、結果或錯誤訊息。

### REXLiTE NVR（0.18.4 起）

中樞以版本辨認自家的 NVR：`/api/version` 含 `-rexlite`（例如 `0.18.4-rexlite-0664f893`）。更早的自家版本（`0.16.1-local`）與其他 Frigate 不含，照舊以軟體解碼、每次都重新啟動。

顯示卡解碼：

- 使用者在 NVR 的「設定 → GPU 加速」選擇 Intel 或 NVIDIA。攝影機寫了 `hwaccel_args: []` 就固定用 CPU，選哪一張顯示卡都沒有作用，所以 `add` 不寫這個鍵。
- 顯示卡解不了某台攝影機時，NVR 連續失敗 3 次後自己改用 CPU，不會像舊版一樣耗盡檔案描述元。每次最多等約 30 秒，所以 `verify` 比其他 Frigate 多等 `GPU_FALLBACK_SECONDS`（60 秒，共 150 秒）。
- 交接（`hand_over_decoding`）：更新 NVR 之前由中樞加入的攝影機都寫了 `[]`。中樞看到 REXLiTE NVR 後，隨看門狗每分鐘拿掉最多 `HAND_OVER_CAMERAS`（5）台的 `[]`，即時生效、不重新啟動；每台的偵測串流會重新連線，所以分批。只動中樞加入的攝影機（`managed`）和空的 `[]`，手動寫的 `preset-*` 不動。有攝影機作業進行中時不做；NVR 拒絕時隔 1 小時再試。
- 全部交接完，中樞在自己的儲存記下 `decoding: nvr`。之後看到的 `[]` 是有人在 NVR 設定的，不再更動。中樞看到舊版 Frigate（有人回到舊版）時記回 `hub`，下次更新後重新交接。
- 備份帶著 `decoding`（0.1.76 與更早的備份沒有，視為 `hub`）。`hub` 的備份還原到 REXLiTE NVR 時拿掉 `[]`；REXLiTE NVR 的備份還原到其他 Frigate 時，沒有寫解碼方式的攝影機補上 `[]`。

重新啟動：

- REXLiTE NVR 收到 `POST /api/restart` 時，剛儲存的設定能即時生效就直接套用，回 `restarting: false`；中樞不等待，工作沒有 `restart` 階段，結果的 `restarted` 為 `false`。回 `true`，或沒有這個欄位（其他 Frigate）時，照舊等它重新啟動。
- `?force=true` 一定重新啟動，只有看門狗使用。

2026-12-29 以容器實測（攝影機與 Intel 顯示卡為模擬）：`add` 在 `0.16.1-local` 需 40–46 秒，在 `0.18.4-rexlite` 需 6 秒；顯示卡一直失敗時 48 秒、完全沒有回應時 67 秒，之後由 CPU 解碼。7 台攝影機由 `0.16.1-local` 更新後分兩批交接，每台約 6 秒沒有畫面，NVR 沒有重新啟動。

### 擷取看門狗（自動重啟 Frigate）

Frigate 0.16 每次 ffmpeg 重開都會漏掉檔案描述元；攝影機串流偶爾斷線（重開機、網路抖動、改畫質）累積幾週後，看門狗執行緒停止，這台攝影機一直 0 fps（平台顯示離線），但攝影機本身、go2rtc 即時影像、ONVIF 設定都正常，只有重啟 Frigate 會恢復（2026-11-13 Nick 林口設備，Frigate 已跑 19.7 天）。

- HA 每 60 秒檢查一次（`check_capture`）：啟用中、非範例的攝影機連續 `STALL_SECONDS`（300 秒）沒有畫面，且它的 RTSP 埠（來源網址的 port，預設 554）連得上，就 `POST /api/restart?force=true`（沒有 `force` 時 REXLiTE NVR 可能只套用設定；其他 Frigate 不理會它）。
- 攝影機 RTSP 埠連不上＝真的離線（斷電、拔線），不重啟，免得中斷其他攝影機錄影。
- 有攝影機作業（加入、移除、設定）進行中不檢查；重啟沒有用時拉長間隔：30 分、1、2、4、8 小時；所有攝影機恢復畫面後歸零。
- `status` 的 `frigate.recovery` 帶最近一次自動重啟 `{camera, at}`（HA 重開後清空）；HA log 也有一行 warning。

### camera_info／camera_control（攝影機本身設定）

- 帳密：主機從本機 Frigate 的 `/api/config/raw` 讀這台攝影機的 `onvif` 帳密，沒有則用它的 go2rtc restream 或 ffmpeg 網址裡的帳密；只用於這次請求，不寫入 HA、不回傳、不出現在錯誤訊息。帳密含 Frigate 環境變數（`{FRIGATE_…}`）時回 `camera_credentials_missing`；攝影機改過密碼回 `camera_auth_failed`（請移除後重新加入）。
- 直接以 ONVIF 連攝影機（先試 Frigate 設定的 `onvif.port`，再試 2020、80、8000、8899），不經 Frigate 的 PTZ：Frigate 只在啟動時讀預置點，新存的預置點要重啟才看得到。
- `ptz`：攝影機沒有 ONVIF PTZ 服務時為 `null`，否則 `{presets, panTilt, zoom, reported}`。平台見到 `panTilt: false` 不顯示方向鍵、`zoom: false` 不顯示變焦；沒有這個鍵（攝影機不回答 `GetNodes`，或 0.1.39 以前的主機）視為支援。
  - `zoom`、`panTilt` 來自 ONVIF PTZ `GetNodes`：讀 profile 的 PTZConfiguration 所指的節點（分不出來才讀全部節點），列出該類 space 且範圍不是單一點（`Min` = `Max`）才算。
  - 型號規則（0.1.71 起）只會拿掉 `panTilt`：TP-Link VIGI／InSight 固定式機身（型號數字 2xx 半球、3xx 槍型、4xx 砲塔，例如 InSight S245ZI、LPR345Z）一律 `panTilt: false`。這類變焦機種有 PTZ 服務，節點卻可能列出用不到的 pan/tilt space。5xx（VIGI C540V）與其他廠牌只看 ONVIF。型號取自 ONVIF `GetDeviceInformation`；它沒寫出 VIGI／InSight 時，改看這台攝影機在 Frigate 的名稱（加入時主機建議的就是型號）。
  - `reported`（0.1.71 起，只供查問題，平台不使用）：`maker`、`model`、`node`（讀的節點 token，讀全部時為 `null`）、`spaces`（列出的 space 與 `x`／`y` 範圍，最多 12 個）、`defaults`（PTZConfiguration 的預設 space，Frigate 依此判斷）、`panTilt`／`zoom`（只看 ONVIF 的答案）、`fixedMount`（型號規則依什麼成立：`"model"`、`"name"`，不成立為 `null`）。
  - `move` 的方向屬於上次 `camera_info` 回報為 `false` 的那一軸時，回 `camera_unsupported`、不連攝影機；主機啟動後還沒讀過 `camera_info` 時照常移動。
- `move`：主機送 `ContinuousMove`，`seconds` 後一定送 `Stop`；雲端斷線也不會讓攝影機一直轉。同一台攝影機的操作依序執行。
- `goto`：`GotoPreset` 後等 2.5 秒取一張畫面；`move` 等 0.6 秒。畫面取自 Frigate `latest.jpg`（`X-Cache-Bypass`）。
- `save_preset` 不帶 `token` 為新增，帶 `token` 為覆寫（目前位置＋新名稱）。
- `image`：`SetImagingSettings`（`ForcePersistence`），欄位依 ONVIF 順序；`irCut` 為日夜模式：`AUTO`、`ON`（彩色）、`OFF`（黑白／紅外線）。
- `clock`：`ntp: true` 寫入 NTP 伺服器（預設 `time.stdtime.gov.tw`）並改為 NTP 校時；`false` 以主機時間手動對時。兩者都寫入主機時區，並讀回確認（見下方「時鐘與時區」）。
- `speaker`（0.1.70 起）：一律 `null`（不確定）。能不能通話只在按「通話」時判斷（見 webrtc 的 `talk`），主機不會為了這個另外連攝影機。平台見到 `null` 照樣顯示「通話」。
  - 0.1.69 用 ONVIF Media `GetAudioOutputs` 判斷，結果不準：南港的 VIGI C540V 有喇叭，卻沒列出任何音訊輸出，主機回 `false`，平台因此不顯示「通話」。已不使用。

### 時鐘與時區（0.1.72）

畫面上印的時間是攝影機的本地時間：它的 UTC 時鐘加上它自己的時區。UTC 時鐘準、時區卻沒設（UTC+0）的攝影機，畫面會慢 8 小時，只看 UTC 時鐘看不出來。所以 `clock` 同時回報兩者：

| 欄位 | 內容 |
| --- | --- |
| `cameraTime`、`driftSeconds` | 攝影機的 UTC 時鐘（ISO 8601），以及它比主機快幾秒 |
| `localTime` | 畫面上印的時間，不帶時區（`2026-12-07T02:49:35`）；攝影機沒回報 `LocalDateTime` 時為 `null` |
| `zoneOffsetMinutes` | 攝影機的時區：本地時間比它的 UTC 時鐘快幾分鐘（UTC+8 為 `480`）；無法得知時為 `null` |
| `hubOffsetMinutes` | 主機（Home Assistant）的時區。和 `zoneOffsetMinutes` 不同，就是畫面上的小時不對 |
| `timeZone` | 攝影機回報的時區字串原文（`GMT-8GMT`、`CST-8`…），只供查問題 |

`camera_control` 的 `clock` 與 `activate` 寫時區的方式：

1. ONVIF 要的是 POSIX TZ，正負號相反（UTC+8 寫成 `-8`）。各家攝影機接受的寫法不同，讀不懂時多半不報錯、留在原本的時區。
2. 所以每寫一個寫法就讀一次 `GetSystemDateAndTime`，看 `LocalDateTime` 有沒有到主機的時區；還沒到就等 1 秒再讀一次，仍然沒到就換下一個寫法。最多 6 個寫法、最多 20 秒。
3. 順序：`UTC-8`、攝影機自己回報的寫法換成主機的時區（`GMT+0GMT` → `GMT-8GMT`）、`CST-8`、`GMT-8`、`GMT-08:00`、正負號照日常寫的 `UTC+08:00`。攝影機回報的時區和本地時間看得出它怎麼寫正負號時，先寫它自己的寫法，且只寫同一種正負號。
4. 寫完跑到相反的時區（把 `UTC-8` 讀成 UTC−8）時，依它這時回報的寫法換成另一種正負號。
5. 都沒到：本地時間沒動過的留下第一個寫法；動過但沒對的寫回原本的時區。
6. TP-Link VIGI／InSight 且 Frigate 用的帳號是 `admin` 時，再用攝影機網頁自己的方式寫：`{"method":"set","system":{"basic":{"timezone":"UTC%2B08%3A00","zone_id":"Asia%2FTaipei"}}}`（兩個值都 URL 編碼；主機的時區不在網頁的清單時，用清單裡同一個時差的第一個時區），寫完再讀回確認。
7. 攝影機不回報 `LocalDateTime` 時無法確認，只寫一次 `UTC-8`。

`clock` 回傳的 `zone`：`wantedMinutes`（主機的時區）、`applied`（`true`／`false`／`null` 無法確認）、`tried`（每個寫法的 `tz` 與寫完後的 `offsetMinutes`，被拒絕的是 `refused: true`）、`page`（有試網頁時：`written`，或 `not_admin`、`camera_web_unsupported`、`camera_auth_failed` 等原因）、`pageOffsetMinutes`。平台在 `applied` 為 `false` 時提示到攝影機網頁設定時區。

主機自己的時區不對時（Home Assistant 設成 UTC），攝影機會被對到那個時區：先改主機的時區再對時。

讀回確認靠攝影機回報的 `LocalDateTime`：回報不實的攝影機（本地時間永遠等於 UTC 時鐘，畫面卻是對的）會被當成時區沒套用。目前沒有遇過這種機型。

2026-12-07 只以辦公室的 InSight LPR345Z 驗證過讀取（回報 `GMT-8GMT` 與 `LocalDateTime`）；實機寫入尚未測試。

### webrtc（即時影像與通話）

- 只有這一次 SDP 交換經過雲端；影像與聲音由瀏覽器直連主機的 go2rtc（點對點），找不到直連路徑時才經平台的 TURN 轉送。瀏覽器應等 ICE 收集完成再送出 offer（非 trickle）。
- 預設子串流，雲端流量最低；`main` 為主串流。
- 通話：呼叫攝影機的 ONVIF 語音回傳通道（RTSP backchannel）。Frigate 的 restream 都關閉 backchannel（`#backchannel=0`），通話改用 `<camera>_talk`：主機以 Frigate 設定裡的串流網址（含帳密）向 go2rtc 建立（只在主機內）。回傳的 `talk` 判斷方式：
  - 交換完成時，go2rtc 已為這次通話連上攝影機。主機讀 go2rtc 目前的狀態（`GET /api/streams?src=<camera>_talk`，不帶 probe 參數，不會另外連攝影機），看列出的媒體有沒有 `audio, sendonly`（回傳通道）。
  - go2rtc 列不出來時，才看 answer 是否接收音訊。
  - 只看 answer 不準：瀏覽器送出麥克風時，不論攝影機有沒有回傳通道，go2rtc 都答 `sendrecv`（2026-12-04 南港六台攝影機，連關閉 backchannel 的 restream 也一樣）。所以 0.1.69 以前的 `talk` 一律為 `true`。
- `quality`（`camera_control`）：ONVIF Media v1 `SetVideoEncoderConfiguration`，送回完整設定、只改解析度／幀率／位元率，`ForcePersistence`。解析度只能選攝影機 `GetVideoEncoderConfigurationOptions` 回報的值。之後串流名稱跟著改；偵測串流改成另一種長寬比時，偵測尺寸也跟著改（見「串流名稱」）。

### recordings／playback（歷史紀錄）

- `status` 的 `bridgeVersion` 為 2 起才有這兩個指令。
- 錄影清單：`/api/<camera>/recordings` 一定同時帶 `after`、`before`（Frigate 的預設值在它啟動時就固定了）；`/api/review` 不帶 `reviewed`（0.17 的 `reviewed=1` 只列已被標成看過的）；`/api/recordings/summary` 用主機時區。後兩項失敗時，時段照樣回傳。
- 回放和即時影像一樣，只有 SDP 交換經過雲端。主機每次回放在 go2rtc 建一條串流 `rexlite_playback_<8 碼>_<camera>`，來源是 Frigate 自己的 VOD：`ffmpeg:http://127.0.0.1:5000/vod/<camera>/start/<s>/end/<e>/index.m3u8#input=file#video=copy`。go2rtc 在 Frigate 容器內，nginx 一律在 5000（不論主機發佈成 5050 或 5000）；`#input=file` 是 `-re`，照實際速度播放，影像不重新編碼。
- VOD 把時段內的錄影首尾相接、跳過沒錄的空檔。Frigate 0.17.1 會把第一段的起點往前對齊到關鍵影格（`get_keyframe_before`），主機看不到關鍵影格在哪，所以回放一律從「含 `start` 那段錄影」的開頭播（最多早一段，約 10 秒；開頭與前一段重疊時再往前），VOD 起點設在那段開頭後 1 毫秒，避開剛好在這一刻結束的前一段。`timeline` 照 Frigate 接片段的方式算（重疊的部分播兩次、最後一段裁到 `end`），平台用它把播放秒數換成時間。
- 播到最後 go2rtc 會從頭重播：平台要在時間軸結束時停止，或接著開下一段。換時間（點時間軸、前後跳）就是新的回放。
- 同時最多 4 個回放（每個一個 ffmpeg）；再多回 `frigate_playback_busy`。沒人看的回放串流（go2rtc `consumers` 為空）在下一次回放或每分鐘的檢查時移除。
- 速度固定 1 倍：go2rtc 的 API 只接受設定檔裡的 ffmpeg 輸入範本，改速度要改 Frigate 的 go2rtc 設定並重啟 Frigate。

### 串流名稱（`live.streams`）

Frigate 設定的 `cameras.<camera>.live.streams`（{名稱: go2rtc 串流}）就是 Frigate 畫面與 MAX'Is App 顯示的畫質字樣：主機上的 maxis-home-local-api 把它列為每條串流的 `quality`。攝影機的畫質改了（平台、攝影機網頁或 VIGI App），名稱不會自己變；2026-12-02 瑞司智慧台北 VIGI-C540S 主串流改成 1080P，App 仍顯示加入時的 1520P。

- 名稱依短邊分級，與平台畫質頁相同：≥2160 `4K`、≥1440 `2K`、≥1080 `1080P`、≥720 `720P`、≥480 `480P`、≥360 `360P`，其餘 `<短邊>P`。尺寸不明為 `主串流`／`子串流`；子串流與主串流同級時為 `子串流`，兩條不會同名。`add` 也這樣命名（0.1.67 以前為 `<高度>P`，2688×1520 → `1520P`）。
- 何時改：`camera_control` 的 `quality` 之後，以及每次 `camera_info`（平台打開攝影機設定時），所以在攝影機網頁或 VIGI App 改的畫質也會跟上。App 重新讀取攝影機清單時顯示新名稱。
- 改哪些：只改這台攝影機自己的 restream（`<camera>`、`<camera>_sub`）、名稱是主機取的格式（`1520P`、`2K`、`主串流`…）；自訂名稱與其他串流不動，順序不變（主串流仍在第一個，是 Frigate 與 App 的預設）。
- 對應：restream 播的是 ONVIF `GetStreamUri` 路徑相同、且包含 restream 來源全部 query 參數的那個 profile（攝影機可能另加 `unicast=true` 等），只有一個符合才算。`camera_info` 先依 profile 順序猜（第一個主串流、第二個子串流），猜出要改名才查 `GetStreamUri` 確認；名稱都對時不多送請求。
- 寫法：一次 `PUT /api/config/set`，以 query 參數依序先刪掉 `cameras.<camera>.live.streams`、再逐一寫回（`config_data` 只會新增或修改，改名的串流會排到最後），`requires_restart: 0`：沒有攝影機程序讀這個鍵，立即生效、不重啟 Frigate。名稱含 `.` 或是數字、或串流值會被 Frigate 當 Python 常值解析時，不改。
- 有攝影機作業（加入、移除、設定）進行中時不改，下次 `camera_info` 再補。失敗只記 warning（`Could not rename the live streams of …`），畫質照樣已改好。
- 偵測尺寸：Frigate 把偵測畫面縮放到 `detect.width`×`detect.height`（`add` 取偵測串流當時的尺寸）。`quality` 把偵測串流改成另一種長寬比（例如 640×480 → 640×360）、而 `detect` 仍是舊尺寸時，主機以背景 `configure` 工作寫入新尺寸並重啟 Frigate（約 1 分鐘，REXLiTE NVR 不必重啟；都回 `restarting: true`，表示這個工作進行中），否則快照與偵測會被壓扁；平台攝影機頁會顯示這個工作。只放大縮小（長寬比差 3% 以內）或 `detect` 是手動設定的尺寸，不動。另一個攝影機作業進行中時這次不改（warning `Kept the detect size of …`）。

### 記住攝影機密碼

中樞把攝影機帳密記在 HA 私有儲存（`.storage/rexlite.frigate`，只有擁有者可讀），以 MAC 為鍵（WS-Discovery scope 或中樞 `/proc/net/arp`），IP 變更也認得；只用 IP 比對時，若 MAC 顯示是另一台攝影機就不使用。記住的時機：一鍵開通成功、加入成功、移除攝影機前（Frigate 設定裡的帳密）。`discover` 對還沒加入、已開通且有記住密碼的攝影機標出 `remembered`；`probe`／`add` 沒帶帳密時用記住的密碼，`probe` 回傳 `remembered: true`。最多 200 筆，舊的先刪。

### VIGI OpenAPI 與車牌辨識

TP-Link 為 VIGI／InSight 攝影機公開的控制介面（「VIGI IPC Open API Document」V1.3；InSight LPR345Z 版第 6 章為車牌功能）。攝影機網頁「設定 → 網路設定 → OpenAPI」開啟後，HTTPS 20443 才會接受連線。連不上時訊息寫實際發生的情況：埠拒絕連線 `camera_openapi_off`；沒有回應或網路不通 `camera_unreachable`；加密連線失敗 `camera_openapi_tls`；埠有開但攝影機中斷連線、回應不是 HTTP 或其他連線錯誤 `camera_openapi_connection`（附原始錯誤）。

- 認證：`POST https://IP:20443` `{"method":"doAuth","params":null}` 取得 realm／nonce，回應值為 `SHA256(SHA256(admin:realm:password):nonce:SHA256(POST:doAuth))`，第二次 `doAuth` 回 `stok`；之後每個請求 `POST https://IP:20443/stok=<stok>`，每次新連線（`Connection: close`）。`stok` 在中樞保留 10 分鐘，攝影機回 `-10002`／`-10020` 時重新登入一次。
- 用到的方法：`getDeviceInfo`、`getDayNightMode`／`setDayNightMode`、`getVideoCode`／`setVideoCode`（V1.2 起；舊韌體回 `-10003`，該區段為 `null`）、`getSdCardStatus`、`openBarrierGate`、`lprTriggerMode`（沒有讀取方法，中樞記住平台最後設定的值）、`getUserId` + `searchLprInfo`、`downloadLprImage`。
- 錯誤碼對應：`-10013` → `camera_no_storage`（沒插 microSD，沒有車牌紀錄）、`-10003`／`-10030` → `camera_not_supported`、`-10020` → `camera_auth_failed`、`-10021`／`-10011`／`-10015` → `camera_busy`、`-10022` → `camera_locked`。
- 平台名單與自動開閘：名單存中樞 `.storage/rexlite.lpr`（OpenAPI 沒有名單方法；一鍵設定後另以攝影機網頁 API 同步一份到攝影機，見下節）。攝影機「設定 → 事件 → Alarm Server」新增一筆（一鍵設定會自動填）：主機為中樞 IP（與攝影機同網段的那個）、埠為 HA 的 HTTP 埠、URL 為 `/api/webhook/<id>`、HTTP、不附圖片。攝影機每辨識一次就送 `{"camid","date","plate"}`；中樞依來源 IP 找出 Frigate 裡的攝影機，查名單：白名單且開啟自動開閘 → 攝影機自己開閘的（`cameraGate`）記 `camera`，否則中樞 `openBarrierGate`（`opened`／失敗為 `gate_failed`）；白名單但未開自動開閘 → `auto_off`，黑名單 → `blocked`，其他 → `none`。攝影機自己開閘時中樞不再送第二次開閘訊號（單鍵式閘門會再關上）。來源 IP 不是 Frigate 裡的攝影機時只記錄，不開閘。webhook 只接受區網（`local_only`）的 POST。

### 一鍵設定（攝影機網頁 API）

OpenAPI 的開關、車牌辨識、Alarm Server、攝影機內建白／黑名單與開閘連動只有攝影機網頁能設定，官方沒有文件。`vigi_web` 走攝影機網頁本身用的 JSON API（請求與回應取自 TP-Link 公開的 InSight LPR345Z 網頁模擬器，韌體 1.0.1 Build 251118；登入方式與 VIGICam 專案在 VIGI C540S／C540V、InSight S245 實機記錄的一致），以 Frigate 設定裡的帳密登入：

1. 登入：`POST https://IP/` `{"method":"do","user_management":{"get_encrypt_info":null}}` 回 `key`／`key_2`（RSA 公鑰）、`nonce`（`error_code` 固定 -40401）；`{"method":"do","login":{"encrypt_type":"2","passwdType":"md5","password":…,"username":"admin","keyType":"1"}}`，`password` 為 `RSA-PKCS1v1.5(MD5("TPCQ75NF2Y:"+密碼).upper()+":"+nonce)` 的 base64、URL 編碼，回 `stok`。之後 `POST https://IP/stok=<stok>/ds`；回 -40401 時重新登入一次。密碼錯誤回剩餘次數（`data.time`），不重試，避免鎖定。
2. OpenAPI：`{"method":"set","openapi":{"server":{"enabled":"on","openapi_port":"20443"}}}`，再等 OpenAPI 回應（最多約 8 秒）。
3. 車牌辨識（LPR 機型）：`license_plate_recognition.lpr_para.reg_video` 設 `on`（影像觸發），`lpss_rule.enabled` 為 `off` 時設 `on`。
4. Alarm Server：`report_event` 的 `report_server_list_1..3`；已有同主機、埠、URL 的保留，同主機、埠但 URL 不同的更新，否則新增到空位（三組都滿回 `camera_alarm_server_full`）。
5. 開閘連動：`lpr.device_linkage_info`（觸發 0 車牌／1 警報輸入 × 判定 1 白名單、2 黑名單、3 臨時車、4 無牌）。開啟自動開閘時只有「車牌 × 白名單」輸出繼電器，其他全部關閉；關閉時只關「車牌 × 白名單」。之前沒關過自動開閘的攝影機預設開啟。
6. 名單：`lpr.get_whitelist`（`list_type` 2 白名單、1 黑名單；0 臨時名單不動）。第一次設定先把攝影機上平台沒有的車牌併入平台名單（安裝人員在攝影機上輸入的不會遺失），之後平台為準：每次 `lpr_list_save` 在背景把差異寫到攝影機（`del_whitelist` 每次 50 筆、`mod_whitelist`、`add_whitelist`），新的儲存會取消進行中的同步重新比對；進度在 `listSync`（`running`／`ok`／`failed`、total、added、updated、removed）。有效日轉為中樞時區的當日 00:00:00–23:59:59（沒填為 2000-01-01 到 2037-12-31，攝影機網頁的範圍），名稱寫入備註（最多 16 字）。

每一步各自回報 `ok`／`failed`（名單有差異要寫時為 `running`），登入失敗即停止、不做任何變更。OpenAPI 開啟後最多等約 30 秒；仍連不上時讀回開關，訊息分辨「攝影機沒有套用 OpenAPI 開關」或「已開啟但連不上（原因）」。

2026-10-29 科盛 InSight LPR345Z 實機：網頁 API 登入、車牌辨識、Alarm Server、開閘連動、名單同步皆成功；OpenAPI 開啟後 8 秒內仍連不上（0.1.41）。

OpenAPI 連不上時（`camera_openapi_off`／`camera_openapi_tls`／`camera_openapi_connection`／`camera_unreachable`），一鍵設定過的攝影機（`setupAt`）改走網頁 API：開閘 `{"method":"do","alarm_output":{"lpr_manual_alarm":{"output_dev":1}}}`、辨識觸發 `license_plate_recognition.lpr_para.reg_video` 與 `alarm_input.notify_list_AI1.lpss_enabled`、車牌紀錄 `system.get_user_id` + `license_plate_recognition.search_license_plate`（回應格式與 OpenAPI `searchLprInfo` 相同）。車牌圖片在攝影機網頁是另一條媒體串流，仍只走 OpenAPI。`vigi_info.web` 表示可以改走網頁 API。

### configure（攝影機設定）

`recordDays` 是連續錄影保存天數（Frigate 0.16 起 `record.continuous.days`，舊版 `record.retain.days`）；`eventDays` 同時設定警報與偵測事件（`record.alerts.retain.days`、`record.detections.retain.days`）；`objects` 寫入 `objects.track`。`status` 回傳 Frigate 解析後的目前值（未設定時是 Frigate 預設：0.17 為連續 0 天、事件 10 天、只追蹤 `person`）。

- 只寫有變更的欄位，每個區段（`record`、`detect`、`objects`）各以 `update_topic config/cameras/<camera>/<區段>` 即時套用，不重啟。
- 例外：開啟錄影（原本關閉）時寫入後重啟 Frigate 並等畫面（REXLiTE NVR 即時開始錄影，不重啟）。ffmpeg 只有在啟動時錄影已開啟才會輸出錄影片段（`frigate/config/camera/camera.py`）；以 Frigate 0.17.1 容器實測，即時開啟後 40 秒沒有任何錄影檔，重啟後立即開始錄影。
- 寫入後以 `X-Cache-Bypass: 1` 讀回設定：Frigate 的 nginx 會快取 `/api/config` 5 秒。略過快取的這次讀取也會更新快取，接著的 `status` 就是新設定（含新名稱）。
- `name`：顯示名稱（Frigate `friendly_name`，即 `status` 的 `label`），規則同 `add`：連續空白併成一個、去掉前後空白，須為 1–60 字且不含控制字元，否則回 `frigate_invalid_request`「請輸入 1–60 字的攝影機名稱」。沒有攝影機程序讀這個鍵，以 `requires_restart: 0`、不帶 `update_topic` 寫入：Frigate 0.17.1 的 `config/set` 在 `requires_restart` 為 0 時直接換上新的設定，`/api/config` 立即是新名稱，不重啟、錄影不中斷。只改名稱時只有這一次寫入（與目前名稱相同時不寫）；有其他即時變更時先寫名稱；與開啟錄影一起時併入重啟前的那次寫入。工作結果的 `name` 為寫入後 Frigate 的名稱。`status` 的 `bridgeVersion` 為 2 起支援（平台見到 2 才顯示「修改名稱」）。2026-12-04 以 Frigate 0.17.1 容器實測：改名工作 0.5 秒完成，之後未略過快取的 `/api/config` 與 `status` 都是新名稱，Frigate 未重啟、錄影持續。
- Frigate 的 `/api/stats` 中 `detection_enabled` 不會反映 `/api/config/set` 的即時變更（stats 用的是啟動時的設定物件），以 `/api/config` 為準。

### 為何加入與移除都重新啟動 Frigate

Frigate 0.16–0.17（含 0.17.1）的即時新增／移除不可靠，已以 Frigate 0.17.1 容器實測（REXLiTE NVR 0.18.4 已修正，中樞送出同樣的要求，它即時套用、不重新啟動）：

- `CameraConfigUpdateSubscriber` 在 Frigate 啟動時只有一台攝影機（新主機的範例攝影機，或第一台真實攝影機）時，只訂閱該攝影機的主題，收不到新攝影機的 `add`。物件處理執行緒因 `KeyError` 停止，錄影維護每 5 秒失敗，所有攝影機的錄影都存不下來。
- 即時 `remove` 會停掉「最後載入」的攝影機，而不是指定的那台（`frigate/camera/maintainer.py`）。

移除前先以即時更新關閉該攝影機的錄影與擷取，等 15 秒讓 Frigate 丟棄它的錄影快取片段，再刪除設定並重啟：已移除攝影機殘留在 `/tmp/cache` 的片段會讓錄影維護持續失敗（`frigate/record/maintainer.py`），影響其他攝影機。

## 錯誤碼

`message` 為可直接顯示的繁體中文。`camera_*`：`camera_invalid_request`、`camera_unreachable`、`camera_auth_failed`、`camera_uninitialized`、`camera_weak_password`、`camera_not_vigi`、`camera_already_active`、`camera_activate_failed`、`camera_onvif_failed`、`camera_stream_not_found`、`camera_rtsp_failed`、`camera_discovery_failed`、`camera_openapi_off`、`camera_openapi_failed`、`camera_not_supported`、`camera_no_storage`、`camera_busy`、`camera_locked`、`camera_search_failed`、`camera_web_failed`、`camera_web_unsupported`、`camera_alarm_server_full`、`camera_alarm_server_failed`、`camera_openapi_tls`、`camera_openapi_connection`。`frigate_*`：`frigate_unreachable`、`frigate_unsupported`、`frigate_busy`、`frigate_camera_exists`、`frigate_codec_unsupported`、`frigate_config_rejected`、`frigate_restream_failed`、`frigate_stream_not_running`、`frigate_camera_not_found`、`frigate_job_not_found`、`frigate_snapshot_failed`、`frigate_no_recordings`、`frigate_playback_failed`、`frigate_playback_busy`、`frigate_interrupted`、`frigate_failed`。
