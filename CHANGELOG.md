# Changelog

## 0.1.81

- **新增：電動窗在 HA 標成窗戶（`device_class: window`），不再跟窗簾一樣。** 兩者的 KNX 位址完全相同，由 REXLiTE ETS App 0.66.2 在「上下」位址的說明寫明。
  - 舊專案在 App 重新套用、再送一次就會更新；實體、名稱和房間都不變。
- 不變：窗簾、百葉、乾接點窗簾照舊。

## 0.1.80

- **修正：現場網路在傳送 ETS 專案時斷兩次，之後最多 30 分鐘都送不進去（App 顯示主機正在處理另一個 KNX 變更）。** 斷線留下的檔案會佔住主機僅有的兩個名額。
  - 現在同一個人再傳時，自己超過 60 秒沒動靜的舊檔案會讓位；正在部署的、別人的都不動。

## 0.1.79

- **修正：換成另一個 ETS 專案，或專案刪掉迴路後，舊的 KNX 實體不再留在 HA 顯示「無法使用」。** 以前只有位址被新實體接手的舊實體才會停用，整個消失的會一直留著。
  - 舊實體是停用、不是刪除：之後送回原本的專案會自動啟用，使用者改過的名稱和房間都還在。
  - 只處理 REXLiTE 自動部署的實體；手動 YAML、在 KNX 介面建立的，以及使用者自己停用的都不動。
- 不變：更新前就留下的舊實體不會自動清掉（部署紀錄裡已經沒有它們）；送回原本的專案再換一次，或在 HA 手動刪除。

## 0.1.78

- **修正：VIGI 攝影機的 OpenAPI 連不上時，顯示真正的原因。** 以前除了逾時和加密失敗，任何連線錯誤都顯示成「20443 埠拒絕連線」，包括埠其實有開、只是攝影機中斷連線的情況。
  - 只有埠真的拒絕連線時才這樣寫；攝影機中斷連線、回應不是 HTTP 等情況各自說明，並附上原始錯誤（新錯誤碼 `camera_openapi_connection`）。
  - 攝影機的 OpenAPI 埠不是 20443 時，一鍵設定會指出它設在哪個埠。
  - 「紀錄與開閘改走攝影機網頁」只在車牌辨識攝影機上顯示。
- 不變：OpenAPI 連不上時，車牌紀錄與開閘照舊改走攝影機網頁。
- 尚未驗證：沒有在實機攝影機上跑過；以本機模擬的連線確認拒絕、中斷、重設、逾時、非 HTTP 與沒有加密各種情況。

## 0.1.77

- **新增：支援 REXLiTE NVR 的 GPU 加速（Intel 與 NVIDIA）。** NVR 0.18.4 起可以在「設定 → GPU 加速」選擇由哪一種顯示卡解碼，但中樞以前把每台攝影機都固定用 CPU 解碼，怎麼選都沒有作用。
  - 新加入的攝影機由 NVR 決定解碼方式；顯示卡解不了某台攝影機時，NVR 自己改用 CPU。
  - 更新 NVR 之前由中樞加入的攝影機，更新後自動交給 NVR 決定：每分鐘最多 5 台，每台中斷數秒，NVR 不重新啟動。手動設定的攝影機不動。
  - 加入後等待畫面的時間由 90 秒加長為 150 秒，顯示卡解不了時，NVR 才來得及改用 CPU。
  - 備份多記一項 `decoding`（由誰決定解碼方式）：舊備份還原到 REXLiTE NVR 時改由 NVR 決定；REXLiTE NVR 的備份還原到其他 Frigate 時，改回軟體解碼。
- **新增：NVR 不必重新啟動時，中樞也不再等 1 分鐘。** 加入與移除攝影機、開啟錄影、還原備份、改偵測尺寸時，REXLiTE NVR 會即時套用設定並回覆 `restarting: false`；工作沒有 `restart` 階段，結果的 `restarted` 為 `false`。
  - 擷取看門狗改送 `POST /api/restart?force=true`：攝影機卡住時要真的重新啟動，不能只套用設定。
- 不變：版本不含 `-rexlite` 的 Frigate（包括目前主機上的 0.16.1）照舊以軟體解碼、每次都重新啟動。先更新中樞或先更新 NVR 都可以。
- 尚未驗證：沒有在實機的 Intel 或 NVIDIA 顯示卡上跑過。
- 測試：
  - `test_rexlite_nvr.py`（17 項）：加入、移除與開啟錄影都不重新啟動；看門狗強制重新啟動；分批交接，只動中樞加入的攝影機；作業進行中不交接，被拒絕時隔 1 小時再試；回到舊版再更新會重新交接；備份在新舊版之間還原。
  - 在本機以這一版的程式連接真的 NVR 容器（0.16.1 與 0.18.4），攝影機與顯示卡為模擬：加入一台攝影機由 40–46 秒縮短為 6 秒，顯示卡一直失敗時 48 秒、沒有回應時 67 秒；0.1.76 加入的 7 台攝影機在更新後分兩批改用顯示卡，每台約 6 秒沒有畫面，NVR 沒有重新啟動。

## 0.1.76

- **新增：RS-232／RS-485 的擴大機與 HDMI 切換器。** 沒有網路控制的影音設備接上主機後，成為 Home Assistant 的 `media_player`：電源、音量、靜音、輸入（`rexlite/av_serial`，見 [影音設備](docs/av-serial.md)）。
  - 內建 Onkyo／Integra／Pioneer（ISCP）、Denon／Marantz、YAMAHA（YNCA）與 ATEN VS481B（HDMI 切換器）；Zone 2、Zone 3 各自一個 `media_player`。其他設備填說明書上的指令（文字或 HEX，可帶設備位址與檢查碼），加入時決定是擴大機、電視或投影機。
  - 介面可選 RS-232 或 RS-485；接在主機的埠、USB 轉接線，或區網的網路序列伺服器都可以。RS-485 是半雙工：等線路安靜才送，忽略自己的回音；自訂指令的設備可以多台共用同一對線。
  - 設備有回應才會加入；輸入名稱盡量讀設備自己的。只能單向控制的設備標示為「假設狀態」，主機重新啟動後保留上次的開關與輸入。
  - 已經給 Zigbee、Z-Wave 或其他整合使用的埠不能選。不增加套件需求：用 Home Assistant 自帶的序列元件，有這類設備時才載入。這個功能出錯不影響雲端連線。
- **新增：投影機，EPSON 優先。** EPSON、BenQ、Optoma，以及任何有 PJLink 的投影機，只要 IP（和投影機的密碼）就能加入，成為 `media_player`：電源、音量、靜音、輸入。
  - 區網先用品牌自己的協議、再試 PJLink，不必選；RS-232 會自動找投影機選單裡設定的鮑率。輸入名稱盡量讀投影機自己的。
  - 開機後馬上選輸入，會等暖機完成再切換；散熱中不能開機會直接說明；PJLink 投影機閒置斷線會自動重撥，不顯示離線。
  - 待加入清單會列出區網上找到的 EPSON 與 PJLink Class 2 投影機，內建 Google TV 或 Google Cast 的也會。
  - 新的 EPSON 機型要先在投影機的網路選單開啟 PJLink 並設定密碼。
- **新增：搜尋得到任何品牌的 AirPlay 喇叭。** Bowers & Wilkins、Marshall、JBL、BOSE、Harman Kardon、B&O、Samsung 聲霸等沒有自己整合的喇叭，待加入清單會列出它們，用 Home Assistant 的 Apple TV 整合以 IP 加入（`rexlite/discovery/scan` 的 `candidates`，`handler: "apple_tv"`）。Apple 與 Sonos 的設備、已加入的，以及 Google Cast 找得到的不重複列出。
- **新增：搜尋得到 Panasonic VIERA 電視。** Home Assistant 有這個整合，但不會自己找，要輸入 IP；現在待加入清單會列出它們（`handler: "panasonic_viera"`）。
- 待加入的流程多回傳 `context.rexlite_host`（有回應的位址），平台用它自動帶入 IP。
- 尚未驗證：沒有接過實機的投影機、擴大機、HDMI 切換器或 RS-485 轉接器；指令依各廠公開的協議文件撰寫。VS481B 讀取狀態的回應格式沒有公開的說明，讀不懂時以上次送出的輸入為準。
- 測試：`test_av_serial.py`（26 項，含兩台設備共用 RS-485、回音、斷線重連）、`test_av_projector.py`（18 項，含密碼、暖機、換協議、鮑率、搜尋）、`test_device_discovery.py`（14 項）；`av_serial_runtime_check.py` 在真的 Home Assistant 載入整個整合，以假的擴大機與假的 EPSON 投影機驗證加入、控制、改名、重新載入與移除。

## 0.1.75

- **修正：一個檔案、一條連線或太多畫面，就讓整戶斷線。** 一戶的所有要求共用一條雲端通道，以前以下情況會讓整戶打不開：
  - 經雲端上傳超過約 12 MB 的檔案：整個檔案放在一則訊息裡，超過主機 16 MiB 的訊息上限，通道直接中斷，檔案也傳不上去。上限改成和閘道相同的 64 MiB（閘道最大收 32 MiB 的檔案）。
  - 同時開著超過 32 個攝影機畫面或長連線（多人觀看時全部加總）：之後的要求全部被拒絕，誰都打不開。上限改成 128 個。
  - Home Assistant 停止讀取其中一條連線：主機停在那裡等它，整戶約 50 秒打不開，最後通道中斷。現在資料先留在那條連線自己的緩衝區，其他要求照常；緩衝區滿 4 MiB 而且 10 秒沒有讀取時，只關掉那一條。還在讀、只是比較慢的連線不會被關。
  - 連上雲端後伺服器沒有回應：以前等 5 分鐘才再試，改成 30 秒。
  - 單次整包回應（`/proxy/`）超過約 48 MB：通道中斷改成只有那個要求失敗。
- **斷線後更快回來：** 重試間隔的上限由 60 秒改成 10 秒。本機測試中，雲端中斷 12 秒時，最慢的主機由恢復後 13–14 秒回來縮短為 5–8 秒；中斷 25 秒時由 27–29 秒縮短為 5–6 秒。
- 不變：憑證被拒絕（401／403）時仍停止重試，由 Home Assistant 引導重新驗證。
- 已知限制：
  - 上傳大檔時，同一戶的其他要求要等整個檔案收完（10 Mbit/s 傳 30 MB 約 34 秒）。
  - 線路太慢、一個檔案收太久時，通道仍會中斷，約 2 秒後自動恢復，檔案沒有傳成功：Home Assistant 2026.6 與更早的版本是超過 45 秒（例如 5 Mbit/s 傳 30 MB），2026.9 是超過 90 秒（例如 3 Mbit/s 傳 30 MB）。0.1.74 也是如此。
  - 一次上傳 30 MB 時，Home Assistant 的記憶體會短暫增加約 200 MB。
- 尚未驗證：沒有在實機上跑過。
- 測試：
  - `test_runtime.py`：沒有被讀取的連線不擋其他要求，觀看者離開後資料仍完整送達；一直不讀的連線被關閉並釋放資料；讀得慢的連線保留且資料完整；60 個同時進行的要求全部成功。
  - `cloud_connection_runtime_check.py`：32 MiB 上傳完整送達且通道不中斷；不回應的伺服器會再試，連上後不受連線時限影響。
  - 在本機以真的 Home Assistant 2026.9.1 與 2026.6.3 載入這一版、連到本機的閘道程式，逐項重現以上情況並與 0.1.74 對照。

## 0.1.74

- **新增：KNX 彩色燈（RGB）。** REXLiTE ETS App 0.47.5 的 `RgbLight`（KNX Contract 3.3.1）：Function 成員 `顏色`／`顏色狀態`（DPT 232.600）對到 HA KNX light 的 `color_address`／`color_state_address`，和開關／狀態同一個 light。
  - 彩色燈沒有自己的 `亮度`：RGB 執行器的 RGB 組常沒有單獨的 5.001，HA 從顏色推亮度。
  - DPT 不是 232.600 的 `顏色` 不當顏色。
  - `MAPPER_REVISION` 20：套用過的 KNX 專案會重新部署一次。
- 電動窗 `Window`（Contract 3.5.0）、App 0.47.5 起 SI 可以加的百葉 `Blind`、地暖 `Heating` 不用改：照舊是 cover、climate。
- 測試：`test_contract_colour_light_and_window_map`、`test_a_colour_of_another_datapoint_type_is_not_a_colour`；ETS App 驗收（`contract/e2e/run_acceptance.sh`，9 個範例含新的 `new-loop-types`）在 Home Assistant 2026.9.1 的 KNX schema 上全部通過。

## 0.1.73

- **新增：系統備份含攝影機設定（不含錄影），換機還原後攝影機不用重新加入。**
  - Frigate 在自己的容器裡，設定檔不在 Home Assistant 的備份內：以前還原到新主機後，攝影機要一台一台重新加入。
  - Home Assistant 寫備份前（`async_pre_backup`），主機把 Frigate 設定檔的攝影機部分存進私有儲存 `.storage/rexlite.camera_backup`：每台攝影機的設定（`cameras`，Frigate 的範例攝影機除外）、它們的 go2rtc 串流（`go2rtc.streams`，含攝影機帳密）與攝影機群組（`camera_groups`）。備份寫完（`async_post_backup`）就刪掉這份複本，只留在備份檔裡。
  - 錄影、快照和 Frigate 的事件資料庫都不備份。
  - 讀的是設定檔原文（`/api/config/raw`）：`/api/config` 會遮住攝影機密碼，還原的攝影機需要它們。
  - Frigate 連不上或沒有攝影機時，備份照常完成、不含攝影機設定。這兩個掛勾都不會讓備份失敗。曾經找到過 Frigate 的主機（記錄跟著備份走）這時回報 `ok: false`；從沒有 Frigate 的主機回報 `ok: true`、0 台，不算漏備份。
- 還原後：Home Assistant 啟動完成時有這份複本，就是剛還原的備份帶回來的。主機等 Frigate 起來，以一個 `restore` 攝影機作業（名稱「N 台攝影機」）寫回：
  - 備份裡的攝影機取代 Frigate 現有的；其他設定（偵測器、MQTT、go2rtc 的其他設定、`version`）保留這台主機自己的。
  - 先為備份裡的串流建立 go2rtc 即時串流，再用 `POST /api/config/save?save_option=saveonly` 一次寫入整份設定。Frigate 先檢查，拒絕時原設定檔不動，剛建立的串流也收回。
  - 備份裡沒有的攝影機（同一台主機還原較早的備份）先即時關掉錄影與擷取，和移除攝影機一樣，再從設定拿掉。
  - Frigate 只重新啟動一次；與備份相同時什麼都不動、不重啟。Frigate 的範例攝影機隨寫回一起拿掉，單獨存在時不算變更。
  - 錄影保存天數依這台 Frigate 的寫法：0.16 起是 `record.continuous`／`record.motion`，之前是 `record.retain`（照 Frigate 自己的遷移規則換算）；`live.stream_name` 換成 `live.streams`。
  - Frigate 不接受備份裡的攝影機原樣時（另一個版本不認得某些鍵），改以主機加入攝影機時自己寫的鍵寫入（串流、名稱、錄影、偵測、保存天數、偵測物件、ONVIF、即時串流名稱），不含攝影機群組，回傳 `trimmed: true`。仍被拒絕時作業失敗：「Frigate 未接受備份裡的攝影機設定，原設定已保留」。
  - 一鍵開通過的車牌攝影機（停車管理系統）：把攝影機的 Alarm Server 指向這台主機（新主機的 IP 可能不同），已經指向的不動。結果在 `alarms`（`kept`／`updated`／`added`／`failed`）。
  - Frigate 還沒起來（新主機還在安裝）時每分鐘再看一次；Frigate 在但寫回失敗時 2 分鐘後再試，共 3 次。寫回途中 Home Assistant 重新啟動，啟動後再做一次。
  - 寫回之前又做了備份：那份備份帶的是還沒寫回的攝影機設定，不是 Frigate 現有的。
- 新的 WebSocket 指令 `rexlite/backup/extras`（管理員）：`{version: 1, cameras: {lastExport, restore}}`。`lastExport` 是上一次備份存了幾台攝影機、有沒有成功；`restore` 是寫回的狀態（`waiting`／`running`／`done`／`failed`）、次數、結果與錯誤。運營平台「系統備援回復」的備份內容用它顯示「攝影機設定」。
- 舊主機做備份時要已是這一版：舊版做的備份沒有攝影機設定。還原會連 `custom_components/rexlite` 一起換成備份裡的版本。
- 尚未驗證：沒有在實機上做過備份與換機還原。
- 測試：
  - `test_camera_backup.py`：備份只留攝影機、串流與群組（不含範例攝影機、保留帳密）；新主機寫回並拿掉範例攝影機、其他設定不動、只重啟一次；相同設定不動作；備份沒有的攝影機先關閉再移除；保存天數依 Frigate 版本換寫法；被拒絕時改寫主機自己的鍵；兩次被拒絕時設定與串流都不動；車牌攝影機指向新主機；Frigate 起來前等待；3 次失敗後放棄；尚未寫回的設定進下一份備份；中斷後重做；較新的格式不寫入；Frigate 停機時記為漏備份（重新啟動後仍記得），從沒有 Frigate 的主機不算。
  - `test_backup_agent.py`：備份掛勾呼叫攝影機複本，出錯也不讓備份失敗。
  - `camera_backup_runtime_check.py`：在 Home Assistant 2026.9.1 上用真的儲存檔（私有權限）、WebSocket 指令與啟動事件，從一台主機備份、在另一台寫回。

## 0.1.72

- **修正：攝影機畫面左上角的時間和運營平台顯示的「攝影機時間」差 8 小時。**
  - 南港展覽館的 TP-Link InSight S385：畫面印 `02:49:35`，平台「時間」分頁顯示 `10:49:06`。
  - 畫面上印的是攝影機的本地時間：它的 UTC 時鐘加上它自己的時區。這台的 UTC 時鐘是準的，時區卻是 UTC+0。
  - `camera_info` 以前只回 UTC 時鐘（`cameraTime`），平台用瀏覽器的時區換算，所以平台上看不出時區錯了。
  - 主機以前只把時區寫成 `UTC-8` 一次，沒有讀回來確認。攝影機讀不懂這個寫法時不會報錯，只是留在原本的時區。
  - 2026-12-07 查證：南港那台主機的 Home Assistant 時區是 UTC。主機對時寫給攝影機的就是自己的時區，所以攝影機被設成 UTC，這是那台畫面印 UTC 的直接原因。主機時區改成 Asia/Taipei 後，「時間」分頁會標出攝影機與主機時區不同，按「對時」寫入並讀回確認。
- `clock`（`camera_info`，以及 `camera_control` 的 `clock` 回傳）多三個欄位，原有的 `ntp`、`server`、`timeZone`、`cameraTime`、`driftSeconds` 不變：
  - `localTime`：畫面上印的時間，攝影機的本地時間、不帶時區（`2026-12-07T02:49:35`）。
  - `zoneOffsetMinutes`：攝影機的時區，本地時間比它自己的 UTC 時鐘快幾分鐘（UTC+8 為 `480`）。
  - `hubOffsetMinutes`：主機的時區。和 `zoneOffsetMinutes` 不同，就是畫面上的小時不對。
  - 攝影機沒回報 `LocalDateTime` 時，`localTime` 與 `zoneOffsetMinutes` 為 `null`。
- `camera_control` 的 `clock`（對時／儲存，手動與 NTP 都一樣）寫入時區後讀回攝影機的本地時間，沒跟上就換一個寫法再寫，最多 6 個、最多花 20 秒：
  - 順序：`UTC-8`（以前唯一寫的）、攝影機自己回報的寫法換成主機的時區（InSight 回報 `GMT+0GMT` → `GMT-8GMT`）、`CST-8`、`GMT-8`、`GMT-08:00`，最後是正負號照日常寫的（`UTC+08:00`）。
  - 攝影機回報的時區和它的本地時間看得出正負號怎麼寫時（`GMT-9GMT` 而本地時間快 9 小時），先寫它自己的寫法，而且只寫同一種正負號。
  - 寫了之後跑到相反的時區（把 `UTC-8` 讀成 UTC−8）：依它這時回報的寫法改用另一種正負號，不再寫會讓它跑錯的寫法。
  - 攝影機回 fault 拒絕某個寫法時跳過它；全部被拒絕才回 `camera_onvif_failed`。
  - 都沒跟上時：本地時間從頭到尾沒動過的，留下第一個寫法（和以前一樣）；動過但沒有一次對的，寫回它原本的時區。
  - 攝影機不回報 `LocalDateTime` 時無法確認，只寫一次 `UTC-8`，和以前一樣。
- ONVIF 寫不進時區時，TP-Link VIGI／InSight 改用攝影機網頁自己的方式寫（`set` `system.basic` 的 `timezone`／`zone_id`，例如 `UTC+08:00`／`Asia/Taipei`），再讀回確認。只在 Frigate 用的帳號是 `admin` 時才試，其他帳號登入網頁會被算成一次登入失敗。
- `clock` 回傳多一個 `zone`：
  - `wantedMinutes`：主機的時區。
  - `applied`：`true` 攝影機的本地時間已在主機的時區；`false` 沒有一個寫法生效；`null` 攝影機不回報本地時間，無法確認。
  - `tried`：寫過的每個寫法（`tz`）和寫完後攝影機的時區（`offsetMinutes`）；被拒絕的是 `refused: true`。
  - `page`（有試網頁時才有）：`written`，或沒寫成的原因（`not_admin`、`camera_web_unsupported`、`camera_auth_failed`…）；`pageOffsetMinutes` 是網頁寫完後讀到的時區。
- `activate`（VIGI 開通）的時鐘同樣寫到本地時間跟上為止。回傳多一個 `zone`：`true`、`false`、`null`（無法確認），或 `"page"`（ONVIF 寫不進去，已改由網頁寫入）。`clock` 仍是「時鐘有沒有寫成」。
- 對時後的 ONVIF 請求改用攝影機的新時間簽 WS-Security：時鐘差很多的攝影機，對時後第一個請求帶的還是舊時間，可能被拒絕。讀時鐘被拒絕時改用不帶驗證的請求再讀一次（`GetSystemDateAndTime` 本來就不需要驗證）。
- `posix_tz` 從 `vigi_setup.py` 搬到新的 `camera_clock.py`，讀寫時鐘都在這個檔案。
- 尚未驗證：實機沒有測過寫入。辦公室的 InSight LPR345Z 只做了讀取：它回報 `GMT-8GMT` 與 `LocalDateTime`，所以讀回確認在 InSight 上可行；S385 接受哪一種寫法、需不需要走網頁，要等南港主機更新後按一次「對時」，由回傳的 `zone.tried` 看得出來。
- 已知限制：讀回確認靠攝影機回報的 `LocalDateTime`。回報不實的攝影機（本地時間永遠等於 UTC 時鐘，畫面卻是對的）會被當成時區沒套用：`zone.applied` 為 `false`、平台顯示時區與主機不同。目前沒有遇過這種機型。
- 主機的時區本身不對（Home Assistant 設成 UTC）時，攝影機會被對到那個時區，`zoneOffsetMinutes` 與 `hubOffsetMinutes` 相同（南港就是這個情形）；先在運營平台「主機資訊 › 時區」改主機的時區，再對時。運營平台在兩者相同但和瀏覽器的時區不同時，也會把兩個時區列出來。
- 測試：
  - 測試替身的攝影機會回 `LocalDateTime`，可以設定它讀得懂哪些寫法、怎麼回報自己的時區、晚一拍才換時區、拒絕寫法、以及有沒有 TP-Link 網頁。
  - 新增的案例：印 UTC 的攝影機一次對好；只讀自己寫法的 InSight 寫到第二個才對；NTP 也確認時區；先寫攝影機自己的寫法；讀成相反時區後改用日常正負號；沒有一個生效（留下 `UTC-8`）；只會跑錯的攝影機寫回原本的時區；慢的攝影機超過 20 秒不再試；沒有 `LocalDateTime` 只寫一次；拒絕的寫法被跳過、全部拒絕回錯誤；網頁備援寫入、ONVIF 成功時不開網頁、非 `admin` 不試、網頁拒絕密碼；開通時的網頁備援；對時後用新時間簽章。

## 0.1.71

- **修正：只能變焦的攝影機被回報成可以轉動，平台因此畫出按了沒反應的方向鍵。**
  - 南港展覽館的 TP-Link InSight S245ZI 是電動變焦半球（2.7–13.5 mm），沒有轉動馬達，`camera_info` 卻回 `panTilt: true`。
  - 原因：0.1.39 起只要 ONVIF PTZ `GetNodes` 的回覆裡出現任何 pan/tilt space 就算可轉動，這台變焦機種的節點也列了。
  - 型號規則：TP-Link VIGI／InSight 固定式機身（型號數字 2xx 半球、3xx 槍型、4xx 砲塔，如 InSight S245ZI、LPR345Z、VIGI C340S）一律 `panTilt: false`。這條規則只會拿掉轉動，不影響 `zoom`；5xx（VIGI C540V）、其他廠牌（含 Tapo）照舊只看 ONVIF。
  - 型號取自 ONVIF `GetDeviceInformation`；它沒寫出 VIGI／InSight 時，改看攝影機在 Frigate 的名稱（加入時主機建議的名稱就是型號）。
- ONVIF 的判讀收緊（所有廠牌）：
  - 只讀 profile 的 PTZConfiguration 所指的那個節點；分不出來時和以前一樣讀全部節點。
  - 範圍只有一個點（`Min` = `Max`）的 space 不算。沒寫範圍的照算。
  - `GetNodes` 沒有回答時和以前一樣不帶 `panTilt`／`zoom`（平台兩者都顯示）；固定式機身此時仍回 `panTilt: false`。
- `camera_info` 的 `ptz` 多一個 `reported`（只供查問題，平台不使用）：型號、讀的節點、列出的 space 與範圍、PTZConfiguration 的預設 space、只看 ONVIF 的答案、型號規則依什麼成立。判斷錯了可以直接從運營後台看出攝影機自己怎麼說。
- `camera_control` 的 `move`：方向屬於上次 `camera_info` 回報為 `false` 的那一軸時，回 `camera_unsupported`、不連攝影機。主機啟動後還沒讀過 `camera_info` 的攝影機照常移動。
- `camera_info` 對有 PTZ 服務的攝影機多送兩個 ONVIF 請求（`GetDeviceInformation`、`GetProfiles`）；沒有 PTZ 服務的攝影機不變。
- 尚未驗證：S245ZI 實際的 ONVIF 回覆沒有紀錄（攝影機只在主機的區域網路內），更新後由 `reported` 可以讀到。
- 測試：測試替身的攝影機新增 `GetNodes`、`GetDeviceInformation` 與 profile 的 PTZConfiguration。新增的案例：S245ZI 列出 pan/tilt 與 zoom 仍只回變焦、方向被拒而變焦照常；VIGI C540V 兩者皆有；其他廠牌只列 zoom；Tapo 與其他廠牌不套型號規則；`GetNodes` 失敗；讀不到型號；ONVIF 型號沒有品牌時看名稱；範圍為單一點；兩個節點時讀 profile 用的那個。

## 0.1.70

- **修正：0.1.69 把攝影機誤判為沒有喇叭，平台因此不顯示「通話」。**
  - 0.1.69 以 ONVIF `GetAudioOutputs` 判斷：南港展覽館的 VIGI C540V 有喇叭，卻沒列出任何音訊輸出，主機回 `false`。
  - 現在 `camera_info` 的 `speaker` 一律為 `null`（不確定）。主機不事先判斷，也不會為此另外連攝影機。
  - 平台照樣顯示「通話」，按下時由 `webrtc` 的 `talk` 回答能不能通。
- **修正：`webrtc` 的 `talk` 以前一律為 `true`。**
  - 瀏覽器送出麥克風時，不論攝影機有沒有回傳通道，go2rtc 都答 `sendrecv`（2026-12-04 南港六台攝影機皆如此），而主機只看 answer。
  - 現在交換完成後，主機看 go2rtc 為這次通話連上的攝影機有沒有回傳通道（`audio, sendonly`）。這只讀 go2rtc 的狀態，不另外連攝影機。
  - go2rtc 列不出來時，才看 answer。
- 移除 0.1.69 為 `speaker` 加的 ONVIF `GetAudioOutputs` 與 `CameraError.fault`。
- 測試：
  - 測試替身的 go2rtc 改成和真的一樣：不論有沒有回傳通道都答 `sendrecv`；`/api/streams` 只在通話連線中列出媒體。
  - 新增的案例：`camera_info` 不 probe、不建 `<camera>_talk`；通話時有回傳通道、沒有回傳通道；`talk` 的備援。

## 0.1.69

- **新功能：運營平台「歷史紀錄」可以看 Frigate 的錄影。** 兩個新指令（`bridgeVersion` 2）：
  - `recordings`：攝影機一段時間（最多 2 天）的錄影時段、Frigate 的警報／偵測、有錄影的日期，以及攝影機目前是否錄影。
  - `playback`：和即時影像一樣，只有瀏覽器的 WebRTC offer 經雲端送到主機，影像由主機的 go2rtc 直接傳給瀏覽器。每次回放在 go2rtc 建一條串流，來源是 Frigate 自己的 VOD（錄影首尾相接、跳過空檔），影像不重新編碼、照實際速度播放；一次最多 1 小時，回傳 `timeline` 讓平台把播放秒數換成時間。
  - 從含該時間那段錄影的開頭播：Frigate 0.17.1 會把 VOD 第一段往前對齊到關鍵影格，主機看不到位置，從別處開始，平台的時間會差到一個關鍵影格間隔。
  - 同時最多 4 個回放；沒人看的回放串流在下一次回放或每分鐘檢查時移除。
- **新功能：監視系統設備可修改攝影機顯示名稱（Frigate `friendly_name`，不需重啟）。** `configure` 新增 `name`（1–60 字，規則同加入攝影機）。沒有攝影機程序讀這個鍵，以 `requires_restart: 0`、不帶 `update_topic` 寫入，Frigate 立即換上新設定，`status` 馬上是新名稱、錄影不中斷；與開啟錄影一起改時併入重啟前的那次寫入。與 `recordings`／`playback` 同屬 `bridgeVersion` 2：平台見到 2 才顯示「修改名稱」。
- **新功能：`camera_info` 多回 `speaker`，平台事先知道攝影機有沒有喇叭。** 以前要真的開始通話（`<camera>_talk`）才知道，所以第一次打開任何攝影機都會顯示「通話」（使用者：「沒有支持喇叭/PTZ , 可以不顯示。」）。主機以 ONVIF Media `GetAudioOutputs` 詢問、最多等 3 秒：列出音訊輸出為 `true`；沒有任何輸出，或回 `ActionNotSupported`／`AudioOutputNotSupported` 這類「不支援」的 fault 為 `false`；逾時或其他錯誤為 `null`（不確定，平台照樣顯示「通話」）。`CameraError` 另帶 SOAP fault 的內容（`fault`），只供主機判斷、不回傳。
- 測試：時段合併、回放起點與時間軸（空檔、重疊、結尾裁切）、警報與日期、Frigate 查詢參數、回放串流的建立、失敗清除、上限與移除；改名的整理與檢查、只改名稱時一次即時寫入不重啟、與開啟錄影一起時併入重啟前的寫入；喇叭的有、無、不支援（SOAP 1.2 子碼）、其他錯誤與逾時。

## 0.1.68

- **修正：平台改了攝影機畫質，MAX'Is App 仍顯示舊的解析度（例如 1520P）。** App 的畫質字樣是 Frigate `live.streams` 的串流名稱（主機上的 maxis-home-local-api 列為 `quality`），加入攝影機時以 `<高度>P` 寫死；平台「畫質」只經 ONVIF 改攝影機，名稱不變。2026-12-02 瑞司智慧台北 VIGI-C540S：主串流已改 1080P，App 仍是 1520P。
  - 名稱改用平台畫質頁的分級（依短邊：4K／2K／1080P／720P／480P／360P），加入時就這樣命名。
  - 畫質儲存後，以及平台每次讀攝影機設定（`camera_info`）時，主機把名稱對成目前尺寸；在攝影機網頁或 VIGI App 改的畫質也會跟上。一次 `config/set` 寫入、順序不變（主串流仍是預設），不重啟 Frigate。只改主機取的名稱，自訂名稱不動。`camera_control` 的 `quality` 另回 `liveStreams`。
  - 偵測串流改成另一種長寬比時，`detect` 尺寸跟著改，並在背景重啟 Frigate（約 1 分鐘，回 `restarting: true`），快照與偵測不再被壓扁；只放大縮小不重啟。
- 測試：畫質變更後一次改名、攝影機端變更由 `camera_info` 補正、只改位元率不動 Frigate、自訂名稱保留、同比例不重啟、改比例重啟 Frigate、Frigate 拒絕改名時畫質仍儲存。

## 0.1.67

- **新功能：溫控面板沒有冷氣接收端時，HA 當它的閘道，產出 KNX climate。** 面板（例如 GVS SKtt 設成 VRF）的指令物件只送不收、專案裡沒有任何設備收冷氣指令時，原本整台略過（`command_address_not_writable`）。現在只要這台的**每個**指令位址都沒人收，而且每個指令都有面板可寫的狀態位址，就產 climate，指令／狀態對調：HA 寫狀態位址（面板畫面跟著變），聽指令位址（面板操作 HA 跟著變），不需要另寫回音。有任何一個指令有接收端（例如閘道只收開關）仍照舊略過。2026-12-01 建材展 2F：SKtt ×6 原本 48 個位址略過、要手寫 climate package。
- **修正：名稱「…開關狀態」被當成獨立開關。** 名稱對照表沒有「開關狀態」（中間沒有分隔字元，「狀態」比對不到），可寫的 1 bit 狀態位址落到 fallback 變成 switch。補上「開關狀態」／「on/off status」。建材展 v9 多出 6 個「冷氣 開關狀態」switch。
- `MAPPER_REVISION` 19：重傳同一個 knxproj 會重新規劃。
- 測試：無接收端的溫控面板產 climate 且位址對調、部分有接收端仍略過。

## 0.1.66

- **修正：拿掉造成「已手動設定」的設定後，重新上傳同一個 knxproj 還是沿用舊的 partial 結果。** 同一份檔案、同一版 mapper 重傳時，部署會直接沿用上次結果；但「手動／UI 實體已存在」而略過的實體（`existing_manual_or_ui_entity_preserved`）取決於主機上其他設定，不是專案本身。現在重傳時先核對：上次因手動設定略過的位址若已不再是手動設定，就重新規劃，實體會補上；手動設定沒變則照舊沿用、不重新載入 KNX。2026-12-01 建材展場：0.1.65 修好 `knx: event:` 誤擋後重傳 v7，12 盞燈仍被略過。
- 測試：手動設定拿掉後重傳同一檔案，實體會部署。

## 0.1.65

- **修正：KNX 連不到閘道時上傳 knxproj，部署卡住、回滾失敗，KNX 整合一直離線到 HA 重啟。** 部署要重新載入 KNX 整合；tunnel 斷線時 xknx 停止會一直等傳送佇列清空，60 秒逾時把卸載取消，設定項目卡在 `UNLOAD_IN_PROGRESS`，回滾再載入也被 HA 拒絕（`OperationNotAllowed`）。2026-12-01 建材展場（閘道 IP 從 DHCP 換掉）實際發生。
  - 寫入任何設定前先確認 KNX 已連線；沒連上就回 `knx_not_connected`，設定與實體都不動。
  - 重新載入逾時回 `knx_reload_timeout`；設定項目已卡住時回滾回 `ha_restart_required`（錯誤碼 `…:rollback_failed:ha_restart_required`），並保留交易紀錄，HA 重啟後下一次部署先把回滾做完再部署。
- **修正：設定檔有 `knx: event:`（或 `expose:`）監聽某些群組位址時，同位址的燈等實體被當成「已手動設定」而略過。** `event`／`expose` 只監聽或送出電報、不建立實體，不再算進手動位址。展場的狀態回音 package 用 `knx: event:` 聽 12 盞燈的指令位址，上傳後只部署了 9 個感測、12 盞燈全被略過（`existing_manual_or_ui_entity_preserved`）。
- 測試：斷線時不改設定、重新載入卡住時回報需重啟且重啟後可恢復、`event`／`expose` 位址不擋實體。

## 0.1.64

- **修正：更新或重新啟動後，REXLiTE AI 設定項目停在「未載入」、雲端連線不再恢復。** 0.1.7 起 `manifest.json` 的 `after_dependencies` 陸續列了 KNX、MQTT、Thread、備份、藍芽、recorder 等整合；HA 啟動時會等它們，而且其中任何一個啟動失敗（例如 KNX YAML 有一行不合法），HA 就拒絕載入 REXLiTE AI：記錄檔出現 `Unable to set up dependencies of 'rexlite'. Setup failed for dependencies: ['knx']`，設定項目顯示「未載入」，雲端通道不會啟動，也就無法從平台遠端修復。從沒有這些相依的 v0.1.5 直接升級的主機最容易遇到。
  - `after_dependencies` 全部移除，REXLiTE AI 不再等待、也不再受其他整合啟動結果影響。這些整合本來就只在平台送出指令時才用到，改為用到時才查找；整合不存在或沒載入時，各功能照舊回報無法使用。
  - 已用 Home Assistant 2026.2.3 實測：設定檔放一行不合法的 KNX YAML，0.1.63 設定項目「未載入」、通道不連線；0.1.64 照常載入並連上雲端。
- 啟動時每個選用功能（設備探索、Thread、HomeKit、Tapo 紅外線、Node-RED、攝影機、HACS 綁定、KNX 部署、網路流量、跳電紀錄）各自載入與註冊：任何一個失敗只記錄 `Could not start …; the cloud service still loads`，其餘功能與雲端通道照常啟動。之前只有其中三個有保護。
- 測試：`tests/test_manifest_dependencies.py` 擋 `after_dependencies` 被加回來，以及靜態 `import` 其他整合（hassfest 會因此要求把它列回 manifest）。

## 0.1.63

- **Node-RED 的 Modbus 節點自動備妥**：日立冷氣（RS-485）流程需要的 `node-red-contrib-modbus`，案場不用再到 Node-RED「管理節點」手動安裝：
  - HA 啟動約 1 分鐘後，檢查主機自己的 Node-RED（add-on 或 IPC 安裝器的本機容器）；缺少就在背景經 Admin API 安裝，Node-RED 不用重啟。失敗（例如暫時不能連網）每 30 分鐘再試，最多 6 次。
  - 平台開啟「加入冷氣／窗簾／電子鎖」精靈讀取 `rexlite/nodered/status` 時，若仍缺少也立即在背景安裝（10 分鐘內最多一次）；`nodeRed.moduleInstall` 回報 `installing`／`installed`／`failed` 與訊息。
  - 部署照舊會再檢查；背景安裝進行中時部署等它完成，不重複安裝。
  - 安裝固定版本：Node.js 22 以上（Node-RED 5）用 5.62.1，Node.js 18／20 用 5.45.2（依 Node-RED `/diagnostics` 的 Node.js 版本；讀不到時先試 5.62.1 再試 5.45.2）。只有一個版本可試時失敗會再試一次；錯誤訊息帶 Node-RED 的原因。Node-RED 回 `module_already_loaded`（「管理節點」剛裝好）視為成功。
  - 以網址指定的 Node-RED 不預先安裝，只在部署需要時安裝。
- 修正：HA 重新啟動後，平台查部署進度（`rexlite/nodered/job`）會回「找不到部署作業」，精靈無法接續；現在先讀取保存的作業紀錄，回報 `failed`／`interrupted` 等實際結果。
- 已在 Node-RED 5.0.4 實測：背景安裝 5.62.1（14 個節點）後部署平台產生的日立冷氣流程，以及未預裝時由部署自動安裝。

## 0.1.62

- **Tapo H110 免帳號連結**：`rexlite/tapo_ir` 的 `link` 可以不帶 `username`／`password`（兩個都空）。python-kasa 會在主機這端比對 H110 的 KLAP 挑戰：沒綁過 Tapo 帳號的 H110（空白帳密或 TP-Link 出廠帳密）直接連上，不用登入；已綁帳號的回 `tapo_ir_account_required`（「這台 H110 綁定了 Tapo 帳號，請登入一次」），平台再請使用者登入。
  - 只送一次 handshake1，帳密在主機端比對，H110 不會記成登入失敗。
  - 免帳號連結的 H110 不存帳密雜湊，`account` 為空字串；之後 H110 若綁了帳號，任何操作回 `tapo_ir_account_required`。
  - 只填帳號或只填密碼仍回 `tapo_ir_invalid`。
  - `hubs` 多回 `accountOptional: true`，平台據此先試免帳號（舊版沒有這個欄位，平台照舊要求帳號）。
- CI：`tapo_ir_runtime_check.py` 用 python-kasa 真實的 KLAP handshake1 檢查空白、出廠、已綁帳號三種 H110。

## 0.1.61

- **Tapo H110 紅外線遙控**：新 WebSocket 指令 `rexlite/tapo_ir`（管理員），給 MAX'Is 運營平台「Matter › Tapo H110 › 紅外線」在平台上新增遙控器，不用 Tapo App：
  - `hubs`（`discover: true` 在區網找 H110）、`link`（Tapo 帳號登入一次）／`unlink`、`remotes`（遙控器與按鍵，不含紅外線波形）。
  - `learn`／`learn_status`／`learn_stop`：H110 進入接收模式，等原廠遙控器按一下（5–120 秒），學到的訊號以 `captureId` 暫存 10 分鐘。
  - `save_key`：沒有 `remote` 就建立新遙控器（含第一個按鍵；第一個按鍵沒存成功會刪掉新遙控器），有 `remote` 就新增或重學按鍵；`delete_key`、`rename`、`delete_remote`、`send`（按一下按鍵）、`ac`（Tapo 碼庫冷氣：開關、冷氣／暖氣、16–30°、風速、風向，送完整狀態）。
  - 每個寫入都向 H110 讀回確認才回報完成；寫入不自動重送（避免按兩次或多建一個遙控器），只有 session 過期（H110 沒執行）會重登一次。H110 換了 IP 會在區網重新找到它。
- TP-Link 沒有公開這些指令，請求格式參考 [Loadst0ne/tapo-ir-hub](https://github.com/Loadst0ne/tapo-ir-hub)（MIT，已在實機 H110 使用）。連線用 Home Assistant 內建 TP-Link 整合附帶的 python-kasa（KLAP）；REXLiTE AI 不新增套件需求，主機沒有 python-kasa 時回 `supported: false`，其他功能照常載入。
- 帳號只用來登入：`.storage/rexlite_tapo_ir`（僅擁有者可讀）只存 python-kasa 的帳密雜湊、H110 位址與遮罩過的帳號（例如 `n•••@gmail.com`），不存密碼、不寫進記錄。

## 0.1.60

- **HomeKit／Matter 掃描附診斷**：`rexlite/homekit/accessories` 多回傳 `diagnostics`，用來查「設備在同一網路、也在配對模式，主機卻看不到」：
  - `network`：HA 的網路介面（zeroconf 監聽的 IPv4／IPv6 位址）與主機 IPv6（`/proc/sys/net/ipv6/conf/all/disable_ipv6`、`/proc/net/if_inet6` 的位址與範圍）。Matter 的搜尋與控制都走 IPv6。
  - `zeroconf`：HA zeroconf 的 socket（是否有 IPv6）、快取筆數、A／AAAA 位址紀錄數、看到的服務類型，以及 `_matterc._udp`、`_matter._tcp`、`_hap._tcp`、`_hap._udp`、`_meshcop._udp`、`_airplay._tcp`、`_googlecast._tcp` 的實例數；`_matterc._udp` 另列前 10 筆的 TXT（CM、D、VP、DT、DN、PH）與位址。
  - `bluetooth`：藍芽掃描器數、目前廣播數、5 分鐘內的 Matter（0xFFF6）與 HomeKit 廣播數與名稱。
  - 只讀取，任何一項失敗都不影響設備清單。

## 0.1.59

- **HomeKit 頁也列出等待配對的 Matter 設備**：包裝上的「Works with Apple Home」也包含 Matter 設備（Apple「家庭」列在「其他 Matter 配件」），HomeKit 裝置（HAP）配不了它們。`rexlite/homekit/accessories` 多回傳 `matter`：
  - 網路上的 `_matterc._udp`（HA 為 Matter 整合一直在瀏覽）：只列配對視窗開著的（`CM=1` 剛開機或重置後、`CM=2` 由 Apple「家庭」等其他控制中心開啟分享），帶 `DN` 名稱、`VP` 廠商／產品代碼、`DT` 設備類型、`D` 鑑別碼與位址。
  - 藍芽上的 Matter 配對廣播（服務資料 `0xFFF6`，5 分鐘內）：還沒連上 Wi-Fi 的設備，例如剛重置的 Tapo H110。同一台同時出現在網路與藍芽時只列網路那筆。
  - 每筆：`{id, name, vendorId, productId, deviceType, commissioningMode, discriminator, transport: ip|ble, host, port, lastSeen}`。平台用 Matter 加入（設備的 Matter 配對碼）完成配對；REXLiTE AI 只讀取、不配對。

## 0.1.58

- **HomeKit 設備**：新 WebSocket 指令 `rexlite/homekit/accessories`（管理員，唯讀），列出主機看得到的每一台 HomeKit 配件（包裝有「Works with Apple Home」標誌的設備），給 MAX'Is 運營平台「主機部署 › HomeKit」用。配對仍由 HA 內建的 HomeKit 裝置（`homekit_controller`）完成，REXLiTE AI 不改設備也不送配對碼。
  - Wi-Fi／有線（`_hap._tcp`）與 Thread（`_hap._udp`）讀 HA 的 zeroconf 快取（HA 一直在為 HomeKit 裝置瀏覽這兩種服務）；Wi-Fi 配件要再通過一次 TCP 連線，已關機但快取還在的不列出。藍芽讀 HA 收到、帶 Apple HAP 資料的廣播（5 分鐘內）。
  - 每台帶 `status`：`ready`（可配對，附 HA 待加入流程的 `flowId`）、`paired_elsewhere`（已被其他控制中心配對，例如 Apple「家庭」；HA 會直接略過，不會出現在待加入，要先從「家庭」移除）、`native`（HA 改用原廠整合，`nativeDomain` 例如 `hue`）、`added`（已加入，附 `entryId`）、`ignored`（HA 不支援的型號）。這台 HA 自己的 HomeKit Bridge 不列出。
  - 一併回報 `bluetooth.adapters`（可連線的藍芽介面數）與 `thread`：`routers`（區網上的 Thread 邊界路由器）、`preferredNetwork`（HA 有偏好的 Thread 網路）、`routes`（主機學到的 Thread 網路路由數，讀 `/proc/net/ipv6_route`；0 表示主機沒有接受 IPv6 路由公告，Thread 配件連不到；讀不到為 `null`）。
- `manifest.json` 的 `after_dependencies` 加 `bluetooth`（HA 本來就在第一階段載入 bluetooth，不影響啟動順序）。

## 0.1.57

- **跳電紀錄**：每次 HA 重開都記下原因，跳電與其他重開分開。HA 的計畫停止（重新啟動、`docker stop`、主機關機）都會觸發 `homeassistant_stop`，REXLiTE AI 這時在 `.storage/rexlite_power_events` 蓋章，並記下前一刻是誰呼叫 `homeassistant.restart`／`stop`（HA 使用者名稱，或 `@automation`、`@system`）。下次啟動時說明上一次怎麼結束：
  - 有蓋章：HA 或自訂整合版本變了 → `update`（`changes` 為 `名稱|舊版|新版`，空的一邊是安裝或移除）；有人呼叫重新啟動 → `manual`（`by`）；主機也重開 → `host_reboot`；其他（例如容器重啟）→ `restart`。
  - 沒蓋章、主機沒重開 → `crash`（HA 異常中止）。
  - 沒蓋章、主機重開（`boot_id` 變了）→ 先記 `reboot`，再用 UPnP 問區網的網路閘道器（路由器）WAN 已連線多久：閘道器是在主機最後一次寫入之後才起來 → 改記 `power`（跳電）；閘道器一直在線 → `site: up`（人為重開或當機，不算跳電）；問不到 → `site: unknown`。閘道器可能比主機晚開機，30 秒問一次、最多 10 分鐘。
- 斷電時間取 recorder 該次最後寫入的狀態或事件，復電時間取主機開機時間（`/proc/stat` 的 `btime`）。紀錄存在 `.storage`，最多 200 筆。
- 第一次啟動時從 recorder 的 `recorder_runs`（`closed_incorrect`）補 30 天內的未正常關機；只有最近一次能判斷，更早的記為 `unclean`。
- 備份時（`backup.py` 的 `async_pre_backup`／`async_post_backup`）在該次執行的紀錄標 `backupAt`：還原備份（系統備援回復、換機還原）後記為 `restore`，不會誤記成跳電。
- 新 WebSocket 指令 `rexlite/power_events`（管理員）：`{schemaVersion: 1, startedAt, hostBootAt, events: [{id, kind, lostAt, restoredAt, startedAt, by?, changes?, site?}]}`，新到舊。MAX'Is 運營平台「異常診斷 › 跳電紀錄」讀這裡。

## 0.1.56

- **MAX'Is 雲端備份**：新增 Home Assistant 備份位置「MAX'Is 雲端」（`rexlite.maxis_cloud`，REXLiTE AI 設定項目載入時出現）。MAX’Is 平台在「系統備援回復」開啟「雲端備份」後，HA 的手動與自動備份都會同時存到 MAX’Is 雲端（Google Cloud Storage），一律以主機的備份金鑰加密；檔案直接上傳到儲存空間，不經過平台。從雲端還原時由 HA 自己下載。
- 主機以 REXLiTE AI 的 agent 憑證（tunnel 用的同一組）向平台證明身分，不需要另設帳密；平台依主機擁有者是否訂閱「雲端備份」服務決定能否上傳，未訂閱時 HA 會把這次雲端上傳記為失敗，主機上的備份不受影響。
- 換機還原：舊主機故障時，平台可讓新主機列出舊主機的雲端備份並還原（金鑰由 MAX’Is 代管）。還原後新主機以原主機的身分上線。

## 0.1.55

- 攝影機：**Frigate 擷取卡住時自動重啟 Frigate**。Frigate 0.16 每次 ffmpeg 重開都漏掉檔案描述元，攝影機串流偶爾斷線累積幾週後看門狗執行緒停止，攝影機一直 0 fps、平台顯示「離線」，但攝影機本身、即時影像、ONVIF 設定都正常（2026-11-13 Nick 林口設備 VIGI C540V，Frigate 已跑 19.7 天）。HA 每分鐘檢查：啟用中的攝影機連續 5 分鐘沒畫面、且 RTSP 埠連得上，就重啟 Frigate；連不上（真的離線）不重啟。重啟沒用時間隔拉長（30 分→8 小時），恢復後歸零；攝影機作業進行中不檢查。
- `rexlite/frigate/status` 的 `frigate.recovery` 帶最近一次自動重啟的攝影機與時間。

## 0.1.54

- KNX：**接在 KNX-MQTT 閘道（GVS BTIC-00/01.1）上的冷氣、全熱交換器、除濕機不出 KNX 實體**（REXLiTE ETS App 0.44.0，2026-11-13：公司之後採購 BTIC 取代 IP router）。BTIC 自己經 MQTT 把它們給 HA；mapper 再出 KNX `climate`／`fan` 會重複，日立的原值也會讀錯。Function 的位址只要連到 order number `BTIC-…` 裝置的物件，整個 Function 列 `skipped`，原因 `provided_by_mqtt_gateway`。
- KNX：**日立原值（照大山百里 1.2.30）的冷氣、全熱、除濕機在舊 IP router 案場也不出 KNX 實體**：BTPG（`BTPG-…`）的冷氣 `模式` 位址是 DPT 5.010（日立代碼 0 冷 1 除濕 2 送風 3 自動 4 暖），HA KNX climate／fan 都不能用；連到這台 BTPG 的 Function 列 `skipped`，原因 `vendor_raw_values`（ETS App 會警告 SI 改用 BTIC）。大金（20.105）照舊出 climate。
- `MAPPER_REVISION` 17 → 18：這些案場的冷氣／全熱／除濕機從 HA KNX 實體消失（改由 BTIC 的 MQTT 實體提供）。

## 0.1.53

- 攝影機一鍵開通：支援 **VIGI C340S** 新版網頁的開通格式。C340S 對原本（C540V）的 `set_password` 回 `-50934`；新格式照攝影機網頁「略過」按鈕送出的內容：`password` 為 `MD5("TPCQ75NF2Y:" + 密碼)` 大寫、`passwdType: "md5"`、`reset_pwd_email` 空字串、不帶安全問題。先送 C540V 格式，失敗才改送新格式，C540V 行為不變（2026-11-10 科盛公司 192.168.1.52 真機確認新格式回 0）。
- 開通時攝影機回 `-50932`（已設定密碼）改顯示「攝影機已開通，請輸入開通時設定的密碼」。

## 0.1.52

- 攝影機：VIGI／InSight 的 HTTPS（網頁 API、OpenAPI、一鍵開通）改用共用的 `CAMERA_TLS`：一樣不驗證憑證，但加密套件改用 OpenSSL 完整清單（`DEFAULT:@SECLEVEL=0`）。**VIGI C340S** 只接受 TLS 1.2 `AES256-GCM-SHA384`（RSA 金鑰交換）＋ 1024-bit 憑證，Python 預設（`ssl=False`）只給 ECDHE／DHE，握手失敗，重置後的攝影機被當成「沒有回應」，平台顯示「登入攝影機」而不是「一鍵開通」（科盛公司 192.168.1.52，2026-11-10）。
- 不影響 C540V／LPR345Z 等原本就能連的攝影機（同樣優先用 ECDHE）。

## 0.1.51

- KNX：名稱判斷「是不是燈」改成含 `燈`／`照明`／`light`（**不分大小寫，前後可以緊接字母或數字**）。REXLiTE ETS App 0.43.15 在英文 ETS 介面給英文預設名稱 `Light1`、`DimLight1`、`TunableLight1`；以前的 `\blight\b` 因為 `light` 後面緊接數字或字母沒有字邊界，比對不到。只影響**靠名稱**分類的路徑（縮寫名稱方言、名稱＋角色後綴）；App 產的專案看 ETS Function 類型（FT-1／FT-6），輸出不變。
- `MAPPER_REVISION` 16 → 17：非 App 專案裡名稱像 `Light1`、`DownLight` 的開關迴路，從 HA `switch` 變成 `light`（升版後重新部署）。

## 0.1.50

- KNX：乾接點窗簾（REXLiTE KNX Contract `CurtainImpulse`）**沒有 `關脈衝` 也是一個 `cover`**（REXLiTE ETS App 0.43.8，SI 回饋 2026-11-06）：執行器的「關」通道本來就聽 `上下` 位址（下＝1），另外的關脈衝位址從沒有人送過，新專案不再建立。有 `開脈衝`＋`停脈衝`＋牆面按鍵位址（`上下`、`停止`）就輸出 cover，`開脈衝`／`停脈衝`列 `function_role_not_exposed`。舊專案（有 `關脈衝`）輸出不變。
- `MAPPER_REVISION` 不變（仍是 16）：舊專案的輸出一模一樣；少了關脈衝的新 `.knxproj` 本來就是新的專案指紋。

## 0.1.49

- KNX：**冷氣設定溫度一律 16～30 °C**（不分品牌）：每個 HA `climate` 都帶 `min_temp: 16`、`max_temp: 30`（HA KNX climate 預設 7～35）。GVS BTPG 大金協定在 ETS 把範圍鎖死 16～30（唯讀），HERA 7TS／3TS 畫面（REXLiTE ETS App 0.43.1）與 HA 跟著一致；日立（Modbus）閘道本身不限，靠面板與 HA 擋。
- `MAPPER_REVISION` 15 → 16（每個 climate 多兩個欄位；HA 身分不變，升版後重新部署即可）。

## 0.1.48

- KNX：**全熱交換器 → HA `fan`**（REXLiTE KNX Contract `HeatExchanger`，ETS App 0.43.0：日立清淨型全熱交換器經 GVS BTPG）。Function 有 `開關`／`狀態`（SwitchOnOff／InfoOnOff）＋`{Function 名} 風量`／`風量狀態`（DPT 5.010，1 弱、2 強、3 急）時，輸出一個 KNX fan：`switch_address`／`switch_state_address`＝開關／狀態、`address`／`state_address`＝風量／風量狀態、`max_step: 3`。沒有風量的 Function 照舊是 switch。
- 部署：fan 的 HA 身分照官方 YAML（風量位址，沒有就用開關位址）；手寫 YAML 也接受 `fan`。
- `MAPPER_REVISION` 14 → 15（以前會略過的風量位址現在會對應；舊專案沒有風量，輸出不變）。

## 0.1.47

- KNX：**一個情境位址、多個場景號**（現場做法；REXLiTE ETS App 0.42.18 起全戶情境鍵共用 `0/7/0`，每顆鍵一個場景號 1～64）：同一個位址上有多個已驗證的發送端、各自送不同的場景號時，**每個場景號一個 HA `scene`**（以前視為衝突、整個位址略過）。名稱讀位址的 Comment `1=1F-客廳 按鈕-1；2=客廳 回家`（App 寫的；用「；」分隔，因為 xknxproject 會吃掉換行）；Comment 沒寫到的號碼用「位址名稱 號碼」。HA 身分照舊是「位址＋場景號」。
- 一顆鍵一個位址的舊專案輸出不變；`MAPPER_REVISION` 13 → 14（以前會略過的「同位址不同場景號」現在會對應出情境）。

## 0.1.46

- KNX：乾接點窗簾（REXLiTE KNX Contract `CurtainImpulse`）的 cover 行程時間改讀 ETS：`上下` 位址的 Description 是「房間 · travel_down=18 travel_up=32」（REXLiTE ETS App 0.42.14 起由 SI 在 App 填、到現場量的秒數）時，`travelling_time_down`／`travelling_time_up` 就用這兩個數字。Description 沒有這段（舊專案）或秒數不在 3～300 之間，照舊兩個都 25 秒。只有乾接點窗簾讀 Description，其他實體不受影響。
- `MAPPER_REVISION` 不變（仍是 13）：舊專案的輸出一模一樣；帶秒數的新 `.knxproj` 本來就是新的專案指紋，上傳後一定重新對應。

## 0.1.45

- KNX：乾接點窗簾（REXLiTE KNX Contract `CurtainImpulse`）有牆面按鍵位址（`上下` 1.008、`停止` 1.007）時，改成**一個 KNX `cover`**，不再是開／關／停三個 `button`：`move_long_address`＝上下、`stop_address`＝停止、`device_class: blind`、`travelling_time_down`／`travelling_time_up` 25 秒（照 ipc-dev-1 的現場範本）。HA 跟牆面按鍵、7TS 一樣送到這兩個位址，由 7TS／按鍵面板的 LOGIC 轉成脈衝；三個脈衝位址改列 `function_role_not_exposed`。沒有牆面按鍵位址的舊專案（2026-10-02 以前的 Contract）照舊三個按鈕。
- `MAPPER_REVISION` 12 → 13：升版後已部署的專案會重新對應，窗簾的三個按鈕實體換成一個窗簾實體（unique_id 以 `上下` 位址為準）；用到那三個按鈕的自動化要改用窗簾。

## 0.1.44

- KNX：REXLiTE KNX Contract 的色溫燈多一個「相對色溫」成員（`{Function 名} 相對色溫`，DPT 3.007，按住變暖／變冷，給牆面按鍵用；REXLiTE ETS App 0.42.11 起每盞色溫燈都有）。它沒有標準 ETS Role，以前會列成 `unresolved_function_role`；現在跟「相對調光」一樣列 `function_role_not_exposed`，不進 HA。名稱前綴必須等於 Function 名、DPT 必須是 3.007，否則照舊 `unresolved_function_role`。燈本身（開關、亮度、絕對色溫）不受影響。
- `MAPPER_REVISION` 不變（仍是 12）：只改跳過的原因，不會多或少任何實體。

## 0.1.43

- KNX 情境：GVS CHPBD 按鍵面板應用程式 1.2 的情境鍵也從發送端參數讀場景號。`SCENE_LAYOUTS`／`WALL_KEY_APPLICATIONS` 加入 CHPBD-04 `00BC-12-78B4`、CHPBD-06 `00BD-12-0DBA`（版面同 1.0：`MD-4`、`O-2-0_R-56`、`UP-59_R-62`「8 bit scene number」，已用 D3-7F 匯出專案的應用程式 XML 核對）；CHPBD-02 1.2 `00BB-12-301A` 本來就在表上。REXLiTE ETS App 的 CHPBD-02／04／06 profile 都釘在 1.2，之前這兩款的情境鍵被當成 `missing_explicit_scene_number` 跳過，HA 沒有 scene。D3-7F 專案：0/7/4～0/7/6（CHPBD-06 按鈕-4～6）多出 3 個 scene，skipped 只剩 `function_role_not_exposed`。
- 跟 0.1.29 一樣，新的情境只在**重新上傳** `.knxproj` 時生效（場景號在上傳解析時讀進存起來的專案，mapper 只讀那份）；`MAPPER_REVISION` 不變（仍是 12），升版也不會讓已匯入的專案多出 scene。

## 0.1.42

- OpenAPI 開不起來時改走攝影機網頁介面：一鍵設定過的攝影機，`vigi_control` 的開閘（`alarm_output.lpr_manual_alarm`）、辨識觸發（`lpr_para.reg_video`、`alarm_input.notify_list_AI1.lpss_enabled`）與 `lpr_records`（`system.get_user_id` + `license_plate_recognition.search_license_plate`）在 OpenAPI 連不上時自動改用攝影機網頁 API；車牌圖片仍需 OpenAPI，連不上時回傳明確原因。`vigi_info` 加上 `web`（可改走網頁介面）。
- 一鍵設定的 OpenAPI 步驟：開啟後最多等約 30 秒；失敗時讀回攝影機的 OpenAPI 開關，分辨「攝影機沒有套用 OpenAPI 開關」與「已開啟但連不上（20443 埠拒絕連線／沒有回應／加密連線失敗）」。2026-10-29 科盛 InSight LPR345Z 實機：登入、車牌辨識、推送、開閘連動、名單同步皆成功，只有 OpenAPI 開啟後 8 秒內仍連不上。
- OpenAPI 加密連線失敗另回 `camera_openapi_tls`（附原因），不再一律視為未開啟。

## 0.1.41

- 新增 `rexlite/frigate/vigi_setup`（admin）：VIGI／InSight 攝影機一鍵設定，不必再登入攝影機網頁。以 Frigate 設定裡的帳密走攝影機網頁本身的 JSON API（`vigi_web`；請求格式取自 TP-Link 公開的 InSight LPR345Z 網頁模擬器，登入方式與 VIGICam 專案的實機記錄一致）：開啟 OpenAPI 並等它回應；LPR 機型再開啟車牌辨識（影像觸發）、把 Alarm Server 指向中樞的 webhook、設定開閘連動（只有白名單車牌輸出繼電器）、合併並同步白／黑名單。每一步各自回報結果，登入失敗不做任何變更。
- 白／黑名單存進攝影機：第一次設定先把攝影機上平台沒有的車牌併入平台名單，之後以平台為準，每次儲存名單都在背景同步到攝影機（新增、修改、刪除；進度在 `listSync`）。攝影機自己比對名單、自己開閘，中樞離線也能進出；中樞收到該車牌只記錄為 `camera`，不再送第二次開閘訊號。
- `vigi_control` 的 `auto_gate`：攝影機自己開閘時，改的是攝影機的開閘連動。
- `vigi_info.plates`、`lpr_list.cameras` 加上 `cameraGate`、`cameraList`、`listSync`、`setupAt`；`lpr_list_save` 回傳 `syncing`。
- 尚未以 LPR345Z 實機驗證；失敗的步驟仍可在攝影機網頁手動設定。

## 0.1.40

- VIGI 一鍵開通支援 InSight 機型（如 InSight LPR345Z）：先走官方 OpenAPI 初始化（VIGI IPC Open API Document V1.3 §2.4：`https://<ip>/openapi/initialize` 的 `getEncrptInfo` 取得攝影機自己的 RSA 金鑰，再 `setPassword`），不支援時才用原本攝影機網頁的 `set_password`（VIGI C540V）。網頁 API 沒有回應開通狀態的攝影機，以 OpenAPI 初始化是否開放判斷是否為全新／重置。`activate` 回傳 `method`（`openapi`／`web`）。
- 開通密碼規則同時符合兩種方式：10–32 個可列印字元，含大寫、小寫、數字、符號，不可有 2 個相同的連續字元或 3 個連續字元（`abc`、`123`），不可含 `admin`。
- 中樞記住攝影機密碼（HA 私有儲存 `.storage/rexlite.frigate`，以 MAC 為鍵，IP 變更仍認得）：一鍵開通設定的密碼、加入成功的帳密、移除攝影機時 Frigate 設定裡的帳密都會記住。`discover` 對已記住密碼的攝影機標出 `remembered`（並以中樞 ARP 表補上 `mac`）；`probe`、`add` 沒有帶帳密時自動使用記住的密碼，重置後開通、移除後重新加入都不必再輸入。結果與錯誤訊息仍不含密碼。
- 新增 `rexlite/frigate/vigi_password`（admin）：管理員查看攝影機密碼（例如登入攝影機網頁開啟 OpenAPI、設定 Alarm Server），依 `camera`（Frigate 攝影機）或 `host`。

## 0.1.39

- 新增 TP-Link VIGI／InSight 攝影機的原廠 OpenAPI（官方「VIGI IPC Open API Document」V1.3，InSight LPR345Z 版加上車牌功能）：`rexlite/frigate/vigi_info`、`rexlite/frigate/vigi_control`（admin）。讀取型號／韌體、日夜模式（自動／白天／夜間）、主／子串流編碼（H.264、H.265、H.264+、H.265+）、microSD 狀態；可修改日夜模式與編碼。攝影機需先在網頁「設定 → 網路設定 → OpenAPI」開啟（HTTPS 20443）；沒開啟時回 `openapi.state = "off"` 與開啟說明。認證為官方兩段式 `doAuth`（SHA-256），帳密從本機 Frigate 設定讀取，不回傳、不記錄。
- 車牌辨識（InSight LPR 機型）：遠端開閘（`openBarrierGate`，攝影機繼電器）、辨識觸發方式（畫面／警報輸入，`lprTriggerMode`）、`rexlite/frigate/lpr_records` 查詢攝影機 microSD 上的車牌紀錄（車牌、時間、攝影機名單類別）、`rexlite/frigate/lpr_image` 下載車牌特寫與現場畫面（只回傳要求的那張）。
- 平台車牌名單：攝影機內建的白名單／黑名單沒有 API，名單改存中樞（`rexlite/frigate/lpr_list`、`lpr_list_save`，最多 2000 筆，可設名稱、開始日、到期日、停用）。攝影機的 Alarm Server 指向中樞的 LAN 專用 webhook（`/api/webhook/<id>`，`vigi_info` 回傳要填的主機、埠、URL）；辨識到白名單車牌且該攝影機開啟「自動開閘」時，中樞以 OpenAPI 開閘；黑名單只記錄。每次判斷保留最近 200 筆並觸發 `rexlite_lpr` 事件供自動化使用；同一台車 8 秒內重複回報只處理一次。
- `camera_info` 的 `ptz` 加上 `panTilt`、`zoom`（ONVIF `GetNodes`），只能變焦的槍型攝影機（如 InSight LPR345Z）不再顯示方向鍵。
- `manifest.json` 的 `dependencies` 加入 `webhook`。

## 0.1.38

- 新增 `rexlite/frigate/configure`（admin，背景工作）：MAX’Is 運營平台可直接修改已加入攝影機的錄影、偵測、連續錄影保存天數、事件保存天數與偵測物件（人、車、機車、腳踏車、狗、貓）。只寫有變更的欄位，以 Frigate 即時更新套用，不重啟；只有開啟錄影時會重啟 Frigate（約 1 分鐘），因為 ffmpeg 只有在啟動時錄影已開啟才會輸出錄影片段（Frigate 0.17.1 實測）。
- `rexlite/frigate/status` 的每台攝影機加上 `recordDays`、`eventDays`、`objects`。
- 新增 `rexlite/frigate/camera_info`、`rexlite/frigate/camera_control`（admin）：攝影機本身的設定，以 ONVIF 直接操作：PTZ 方向／變焦（主機端移動後一定停止）、預置點（前往、新增、覆寫、刪除）、影像（亮度、飽和度、對比、銳利度、日夜模式）、時間（NTP 自動校時或以主機時間對時）。帳密從本機 Frigate 設定讀取，只用於該次請求，不另外保存、不回傳。
- 讀取 Frigate 畫面（`latest.jpg`）略過 nginx 5 秒快取。
- 攝影機畫質：`camera_info` 回傳主／子串流的解析度、幀率、位元率與攝影機支援的選項；`camera_control` 的 `quality` 修改編碼設定（ONVIF Media）。
- 新增 `rexlite/frigate/webrtc`（admin）：即時影像與通話的 WebRTC 信令，影像點對點直連主機的 go2rtc，不經雲端轉送；通話使用攝影機的 ONVIF 語音回傳通道（另開 `<camera>_talk` restream）。

## 0.1.37

- 修正加入的攝影機過一段時間後一直離線：Frigate 預設自動選擇硬體解碼，在 Intel 主機會用 VAAPI。2026-10-23 Nick 林口設備的 VIGI C540V 子串流每 30–40 秒解碼失敗一次（`Failed to sync surface`），ffmpeg 重開約 300 次後 Frigate 檔案描述元用盡、看門狗執行緒停止，攝影機一直沒有畫面（平台顯示離線），重開攝影機也不會恢復。
- `rexlite/frigate/add` 寫入的攝影機改為偵測串流一律軟體解碼（`ffmpeg.hwaccel_args: []`）；偵測串流小、5 fps，負擔很小。已加入的攝影機不會自動修改。

## 0.1.36

- 新增 `rexlite/thread/border_routers`（admin）：列出主機區網上的 Thread 邊界路由器（HA zeroconf 已在監聽 `_meshcop._udp`，直接讀快取；快取是空的才另外監聽 4 秒），回傳廠牌、型號、Thread 網路名稱、border agent id，以及是否已設定為 Open Thread Border Router 整合。
- 每台路由器只探測私有 IPv4（沒有才用 ULA IPv6）的 OpenThread REST `:8081/node/ba-id`，回傳 `rest`（`ok`／`closed`／`unreachable`）與可直接加入 OTBR 整合的 `restUrl`。GL.iNet GL-S20 等 OpenThread 路由器需先在路由器開放 8081 埠；Apple TV、Google 等不提供 REST，會是 `closed`。
- 搭配 HA MCP `POST /ha/hubs/:hubId/thread/prepare`（自動加入 Thread 與 OTBR 整合，MAX’Is Matter 加入精靈使用）；舊版主機回 `unknown_command`，精靈顯示「Thread：請更新 REXLiTE AI」。
- `manifest.json` 的 `after_dependencies` 加入 `thread`（只讀它的探索工具；沒有設定 Thread 整合時不會先載入）。

## 0.1.35

- 新增 VIGI 攝影機一鍵開通（`rexlite/frigate/activate`，admin）：全新或重置的 TP-Link VIGI 攝影機在網頁設定 `admin` 密碼前拒絕所有登入，MAX’Is 加入攝影機精靈因此卡在登入（2026-10-23 Nick 林口設備的 VIGI-C540V）。中樞改用攝影機網頁相同的匿名 `set_password` 設定密碼（以網頁內建的 RSA 公鑰加密），再以 ONVIF 寫入中樞的時區與時間；安裝人員不必打開攝影機網頁填國家、時區、安全問題。
- `rexlite/frigate/discover` 對還沒加入的 TP-Link 攝影機標出 `uninitialized`；`rexlite/frigate/probe` 遇到未開通的 VIGI 改回 `camera_uninitialized`（原本是 `camera_auth_failed`）。攝影機 HTTPS 偶爾斷線，查詢失敗會重試一次。
- 密碼先依攝影機自己的規則檢查（9–32 個字元，含大寫、小寫、數字、符號，不可有 `aaa`／`abc`／`123`，不可含 `admin`），不符時回 `camera_weak_password`，不會送到攝影機。
- 以 VIGI C540V（韌體 2.2.0）實測：開通、時區、ONVIF 與 RTSP 主／子串流皆正常。

## 0.1.34

- 修正經雲端重新載入 REXLiTE AI 會讓主機一直離線：HA 2026.8 的 HTTP 伺服器在用戶端斷線時會取消處理中的請求（`handler_cancellation`）。重新載入卸載 REXLiTE AI 時會關掉承載這個請求的 Tunnel，HA 就把重新載入取消在半途，設定項目停在 `unload_in_progress`（不可恢復），只能重新啟動 HA。2026-10-22 Nick 林口設備在 MAX’Is 整合商店按「重新載入」兩次，兩次都這樣斷線。
- 經 Tunnel 收到重新載入本設定項目（`POST /api/config/config_entries/entry/<本項目>/reload`）時，先回 `{"require_restart": false}`，1 秒後由 HA 自己的工作重新載入；Tunnel 斷一下就重新連上。
- Tunnel 結束時（重新載入、網路中斷、切換遠端控制），還在等 HA 回應的請求不再被關掉：連線保留到 HA 開始回應（最長 `request_timeout`），HA 不會把進行中的操作（例：`homeassistant.reload_config_entry`、刪除設定項目）取消在半途。呼叫端自己放棄（`stream_close`）仍照舊中止。
- 從雲端關閉「Cloud service」開關：之前停掉 Tunnel 後，重新啟動那一步會跟著請求被取消，主機整台離線；現在重啟由自己的工作完成，主機維持只回報健康狀態的連線。
- 設定項目卸載後，延遲中的重啟不會再把 Tunnel 帶起來。

## 0.1.33

- KNX mapper（`MAPPER_REVISION` 12）：DPT 9.030（μg/m³，PM2.5／PM10）列為量測值，輸出 HA `sensor`（`type: "9.030"`）。之前只收到 9.029，GVS CSMS 多功能感測器（9 合 1）的 PM2.5、PM10 被當成 `insufficient_supported_entity_metadata` 跳過；CO2、TVOC、甲醛（9.008 ppm）本來就會出。REXLiTE KNX Contract 感測量測新增 CO2／PM2.5／PM10／TVOC／甲醛（ETS App 0.36.0）。
- `MAPPER_REVISION` 從 11 升到 12：已匯入的專案下次部署會重新規劃，有 9.030 位址的多出感測器，其他輸出不變。

## 0.1.32

- KNX mapper（`MAPPER_REVISION` 11）：冷氣風速接受 DPT 5.100「fan stage」（0＝自動、1～4＝低／中／高／超高），輸出 HA `fan_speed_mode: step`、`fan_max_step: 4`、`fan_zero_mode: auto`；DPT 5.001 百分比照舊。REXLiTE ETS App 0.35.0 起，GVS BTPG-04/03.1（KNX-485）接大金冷氣時「風速／風速狀態」是 5.100，7TS／3TS 畫面也改送檔位；Contract 與安裝商方言（`FAN`／`FAN-FB`，例：HQ-2F 的大金集控器）都適用。之前這種風速被當成型別不符整個丟掉，冷氣在 HA 沒有風速可調。
- 同一台冷氣的風速命令與回報一個是 5.001、一個是 5.100 時：Contract Function 整個略過（`role_datapoint_type_mismatch`）；安裝商方言只拿掉風速，冷氣照樣產生。5.010（原始計數）仍不接受。
- `MAPPER_REVISION` 從 10 升到 11：已匯入的專案下次部署會重新規劃（有 5.100 風速的冷氣多出風速，其他輸出不變）。

## 0.1.31

- 修正 KNX 部署在 HA 2026.8（及 2026.1～2026.7）一有窗簾按鈕就失敗：HA 的 YAML `button` unique_id 是「位址_payload」（例：`1/3/3_1`，`payload` 預設 1，`value`＋`type` 換算成原始 payload），部署端卻只用位址，按鈕永遠對不上，驗證階段等滿 20 秒後回滾成 `deployment_failed`。D3-7F（HA 2026.8.0、14 燈＋6 按鈕＋2 情境）兩次部署都是這樣失敗。HA 2026.9 起用自訂 unique_id，不受影響。
- 驗證階段逾時改回 `managed_entities_not_loaded`，並在 HA 日誌寫出「N／M 個已載入」與沒載入的實體；其他非預期例外改用 `_LOGGER.exception` 留下 traceback（之前只回 `deployment_failed`、日誌什麼都沒有）。回傳給平台的錯誤碼仍只有代碼，不帶內容。
- 第一次部署失敗回滾後，不再在 `deployment.json` 留一筆沒有 `identityMode` 的失敗記錄（失敗結果照樣在 `last_attempt.json`）。那筆記錄會被當成舊的自訂 ID 部署，讓 HA 2026.8 之後每次匯入都被 `managed_custom_identity_requires_newer_core` 擋下；0.1.30 已留下的這種記錄（沒有 `managedDigest`）現在直接忽略，不必手動刪檔。

## 0.1.30

- 新增 `rexlite/hacs/bind`（admin，見 `docs/hacs-bind.md`）：MAX'Is運營平台用公司的 GitHub 機器帳號權杖直接綁定 HACS，經銷商不必有 GitHub 帳號。建立與 HACS 自己的裝置登入流程相同的設定項目（`token`、`experimental`）；已有設定項目時結束等待中的 reauth，經 HA 卸載後更新權杖再載入（HACS 的 update listener 會繞過 HA 的 setup lock 自行重載，直接更新已載入的設定項目會撞成 failed_unload）。
- 權杖先向 GitHub `/rate_limit` 驗證（無效、達上限、連不上各有錯誤碼）；不寫入日誌、不回傳，只存在 HACS 的設定項目。指令結構只收 `str`，避免 HA 的 invalid_format 訊息把權杖帶回。
- 需要 HA MCP `/ha/hacs` 的 `bind` 與運營平台後端 `/remote-connections/:agentId/hacs`；舊版主機回 `unknown_command`，平台改走 GitHub 登入。

## 0.1.29

- KNX 情境：GVS CHPB／CHPBD 按鍵面板的「Scene control」鍵也從發送端參數讀場景號（`knx_project_metadata`）。CHPB 沒有 module，每顆鍵的情境物件對應自己那一支的 `8 bit scene number`（新表 `BUTTON_SCENE_LAYOUTS`：2／4／6／8 鍵 Secure 版與 8 鍵非 Secure 版；1 鍵與 6 鍵第 5～6 鍵用另一組 ref）；CHPBD 加入 `00BB-12`、`00BC-10`、`00BD-10` 三個版本（同 `00BD-11` 的版面）。
- 牆面按鍵的情境物件只有發送（產品資料把 Write 關掉），位址上沒有 KNX 接收端。發送端**全部**是這些按鍵時，`enrich_project` 標記 `scene_wall_key`，mapper 不再要求位址上有可寫物件，照樣產生 HA `scene`：這種情境是屋主在 HA／MAXIS APP 掛自動化的觸發點（REXLiTE ETS App 0.33.0 起，7TS 方案的 CHPB 鍵可設成情境鍵）。其他情境照舊要有接收端。
- 讀應用程式 XML 改成串流解析（單檔上限 32 MB、合計 128 MB；一樣拒絕 DTD／entity、只收 UTF-8、Id 不可重複）：CHPB 的應用程式每個約 8.5 MB，只把 CHPB 加進表、照原本 8 MB 上限的話，有 CHPB 的專案會整份放棄、連 3TS 的情境都讀不到。某個應用程式證明不了時，現在只有它自己的鍵不出 scene，不再連累其他設備。
- 新的情境只在**重新上傳** `.knxproj` 時生效（場景號在上傳解析時讀）；`MAPPER_REVISION` 不變。用 120 份案場 ETS 專案（98 份可解析）比對，輸出與 0.1.28 完全相同。

## 0.1.28

- 新增 Frigate 攝影機橋接 `rexlite/frigate/*`（見 `docs/frigate-bridge.md`）：運營平台與 MAX'Is Tool App 經主機把 IP 攝影機加入同機的 Frigate。主機端做 ONVIF WS-Discovery（排除 Windows／NAS 的 WSD 主機）、ONVIF 取串流（攝影機時鐘簽章、2020／80／8000／8899 埠）、RTSP DESCRIBE 驗證帳密與路徑（TP-Link `/stream1`、`/stream2` 等常見路徑備援），再寫入 go2rtc restream 與攝影機設定、重新啟動 Frigate，確認有畫面才算完成，否則還原。
- 加入與移除都以重新啟動套用：Frigate 0.16–0.17 只有一台攝影機時收不到即時新增，物件處理會停止、錄影存不下來；即時移除會停錯攝影機。移除前先停掉該攝影機的錄影與擷取，避免殘留的錄影快取讓其他攝影機的錄影維護失敗。
- 需要 HA MCP 與運營平台後端的 `/ha/frigate`、`/remote-connections/:agentId/frigate`。
- KNX：ETS 專案密碼錯誤時在啟用 KNX 整合前擋下（75d8774）。
- KNX 部署：SI 在平台選「哪些 ETS 情境（REXLiTE 3TS 下方的情境鍵）進 HA」。所有鍵照舊都在 `.knxproj` 裡；新指令 `rexlite/knx/scene_selection`（admin）帶 `excluded: [{address, sceneNumber}]`，沒選的 scene 不寫進產生的 knx YAML、`skipped` 回報 `scene_not_selected`，並立刻重新部署。
- 選擇存在部署 manifest（`sceneSelection`），重試、mapper 升版、同一戶重新上傳都沿用；部署失敗回滾時選擇一起還原。部署結果與 `project_deployment_status` 多回 `sceneKeys`（每個 ETS scene 的名稱、位址、場景號、`selected`），平台據此顯示勾選。`project_capabilities` 多 `sceneSelection: true`。
- 排除的 scene 跟其他 skipped 一樣讓狀態成為 `partial`（雲端驗證規定 `completed` 不能有 skipped）。

## 0.1.27

- KNX mapper（`MAPPER_REVISION` 10）：乾接點窗簾 `CurtainImpulse` 的「關脈衝」也接受 DPT 1.008（Down＝1）。REXLiTE ETS App 0.18.3 起，KAA 關通道直接聽牆面「上下」位址（按「關」本來就送 1），7TS 不再為「關」花一個 LOGIC，一台 7TS 從 2 個窗簾變成 4 個；同一個物件只能有一種 DPT，所以「關脈衝」改宣告為 1.008。原本 1.001 的專案（App 0.14–0.18.2）照舊產生「關」按鈕。
- App 0.18.3 以後匯出的窗簾**需要本版**；舊版 mapper（rev 9）對 1.008 的「關脈衝」回報 `role_datapoint_type_mismatch`，整個窗簾不出實體（已用 App 0.18.3 的 e2e 匯出實測）。

## 0.1.26

- KNX mapper（`MAPPER_REVISION` 9）：REXLiTE KNX Contract 乾接點窗簾 `CurtainImpulse` 的 Function 可以多帶兩個牆面按鍵位址——上下（DPT 1.008，Role `MoveUpDown`）與停止／微調（DPT 1.007，Role `StopStepUpDown`）。GVS CHPB 窗簾鍵與 7TS 畫面按鈕送到這兩個位址，再由 7TS LOGIC 轉成脈衝位址的 1。這兩個位址回報為 `function_role_not_exposed`，不再讓整個窗簾變成 `incompatible_function_roles`；後續的名稱／DPT 分組也不再重新解析它們（否則「停止」會被當成 1.010 而回報型別不符）。三個脈衝 `button` 實體不變。
- REXLiTE ETS App 0.18.1 起匯出的窗簾帶有這兩個位址，**需要本版**；舊版 mapper 會讓這類窗簾整個不出實體。

## 0.1.25

- Node-RED 橋接的 MQTT Broker 自動建議：HA Container（host 網路）的 Broker 設為 `localhost`／`127.0.0.1` 時，本機 Node-RED（IPC 安裝器的 `ha-node-red` 容器，Docker 預設 bridge 網路）連 `localhost` 只會連到容器自己。此時改建議 Docker 主機閘道 `172.17.0.1`（同一連接埠，`source: docker-host`）。0.1.24 以前以 `localhost` 部署的流程心跳不會回報，需重新部署。

## 0.1.24

- Node-RED 橋接新增 Yale／GATEMAN 電子鎖範本 `yale_lock_ya071`（YA071 RF Link Module，RS-232 19200 8N1，經透傳 TCP 序列伺服器）。每個序列埠一把鎖，設備位址固定為 `1`。
- `rexlite/nodered/scan` 對電子鎖送出狀態查詢（`05 91 01 11 81 0F`），回報上鎖與門磁狀態；RF 模組回 `FEh` 時以 `node_red_device_unreachable` 區分「閘道正常、鎖沒有回應」。
- 流程允許 `lock/` MQTT Topic；心跳可帶 `gateway.pollMs`，閘道新鮮度放寬為 1.5 個輪詢週期（上限 10 分鐘），讓每分鐘查詢一次的電子鎖不會被誤判為離線。
- `rexlite/nodered/status` 回傳 `templates`，平台據此判斷此版本可部署的設備類型。

## 0.1.23

- Declare `mqtt` in `after_dependencies` for the Node-RED bridge heartbeat check (hassfest). MQTT remains optional; no behaviour change.

## 0.1.22

- KNX mapper (`MAPPER_REVISION` 8): REXLiTE KNX Contract `CurtainImpulse` —
  a dry-contact curtain on a relay actuator in "switch impulse" mode. A Function
  whose members are the `開脈衝`/`關脈衝`/`停脈衝` addresses (DPT 1.001, no
  standard ETS role) becomes three KNX `button` entities (`{name} 開/關/停`, each
  sending 1). HA's KNX cover cannot drive it (it writes 0/1 on one up/down
  address); a partial set is rejected as `incompatible_function_roles`.
- Deployment accepts the `button` platform (identity: `address`).
- Add administrator-only `rexlite/knx/gateway_scan`: a three-second KNXnet/IP
  search (xknx `GatewayScanner`) that lists interfaces and routers with their
  tunnelling/routing capabilities without starting HA's KNX config flow.
- 新增 Node-RED RS-485 橋接部署（`rexlite/nodered/*`，僅限管理員）：自動找到 HA 的 Node-RED add-on（經 Supervisor ingress，免輸入帳密），或使用指定網址與帳號；可一鍵啟動已停止的 add-on。
- 由主機直接掃描 RS-485 閘道：Somfy SDN 廣播 GET_NODE_ADDR 找出馬達並讀取名稱與位置；日立冷氣經 Modbus TCP 逐一詢問站號。支援以開／停／關辨識窗簾。
- 部署只接受平台產生的單一閘道分頁（節點類型、閘道 IP、MQTT Topic 皆受限制），以 Admin API v2 rev 合併，不影響案場其他流程；缺少的 `node-red-contrib-modbus` 會自動安裝。
- MQTT Broker 帳密在主機端由 HA 的 MQTT 設定填入，不經雲端；部署後以流程的 MQTT 心跳確認 Node-RED 與閘道皆已連線。

## 0.1.21

- Read Deco tracker values with live HA report timestamps so unchanged online nodes and zero-traffic clients do not incorrectly expire.
- Preserve timestamp-based expiry for stopped reporting; do not refresh timestamps merely when diagnostics are requested.

## 0.1.20

- 待加入設備只回傳通過本次 LAN 服務連線檢查的 SSDP / mDNS 項目；不再將歷史探索紀錄、USB 或未知狀態當成在線網路設備。
- 連線檢查限制於探索封包提供的私有 IP 與服務埠，限制併發、總時間並自動關閉連線；不變更或刪除 HA 原有設定流程。
- 回傳在線確認時間，供介面過期後隱藏及同步計數。

## 0.1.19

- Prevent stale SSDP cache entries from blocking active device searches.
  Bound gateway callback setup independently, and keep native SSDP/mDNS scans
  running when optional router identification is slow.
- Verify discovery against HA 2026.6.0 and later published releases in CI.

## 0.1.18

- Add administrator-only, bounded LAN discovery through `rexlite/discovery/scan`.
  Refresh SSDP and mDNS from the HA host and return native pending setup flows.
- Identify unconfigured TP-Link Deco routers from fresh SSDP responses and
  suggest their local management address; keep existing Deco hubs out of pending
  results. Discovery never submits credentials or installs integrations.
- Coalesce concurrent scans, limit their duration and release temporary listeners.
  Powered devices must be network reachable and advertise a supported protocol.

## 0.1.17

- Add Fortinet as a managed HA traffic source provider. Interface SNMP
  counters remain interface-scoped and are never presented as per-client traffic.

- Fix the cloud-service device's firmware label, which remained at 0.1.13
  after installing newer releases. Add a release regression check to keep
  the device version and integration manifest in sync.
- Clarify that installing REXLiTE does not install or authenticate a router
  integration. Per-client traffic needs the router's HA integration or an
  explicitly configured network traffic source. Restart HA after updating.

## 0.1.16

- Add administrator-managed network traffic sources for existing Home Assistant
  rate entities/attributes and SNMP byte counters. Provider labels include
  TP-Link, VIGI, Deco, Zyxel, UniFi and generic devices; actual support depends
  on the device model, firmware and installed HA source integration.
- Expose a read-only, versioned `rexlite/network_traffic` WebSocket response
  for the operations backend. Keep device, interface and router scopes separate;
  credentials and arbitrary source attributes never enter this response.
- Persist source configuration locally through administrator-only actions.
  Protect against failed writes, stale readings, counter resets, reboots and
  duplicate samples. Counter rates are sampling-interval averages.
- Add real HA service, storage and WebSocket checks to the HA 2026.1–2026.9
  compatibility matrix. See `docs/network-traffic.md` for setup examples.
- Includes the previously merged KNX improvements documented in 0.1.13–0.1.15.
  Upgrading requires a full Home Assistant restart; network sources must be
  configured separately and the corresponding operations backend/frontend
  must support the new response.

## 0.1.15

- Fix: the installer `<unit>-Climate-*` dialect added in 0.1.14 emitted
  `climate` rows without `temperature_address` /
  `target_temperature_state_address`. Home Assistant's KNX schema requires
  both, so a single such row made the whole deployment fail schema
  validation (reproduced on a real 25-project corpus with HA 2026.9.1). The
  dialect now also recognises `-Climate-VAL` (DPT 9.001 setpoint),
  `-Climate-VAL-FB` (setpoint feedback) and `-Climate-VAL-REAL-FB` (room
  temperature) and only emits a climate entity when both required
  temperature addresses are proven on the same channel; otherwise the
  command addresses keep their plain fallbacks.
- Map ETS Function members that have no standard ETS DatapointRole by the
  exact `<Function name> <suffix>` convention (prefix must equal the Function
  name, exact DPT still required). This supports colour temperature
  (`色溫`/`色溫狀態`, DPT 7.600 absolute or 5.001 relative), absolute blind
  position and slat angle, and air-conditioner Functions (`FT-0`) with
  on/off, mode, fan speed, setpoint and room temperature.
- Map the standard `HVACMode` role (DPT 20.102) to `operation_mode_address`,
  add `運轉模式`/`運轉模式狀態` labels, and treat heating
  Function types `FT-4`/`FT-5`/`FT-9` as climate.
- Report unmapped Function members as `function_role_not_exposed` (standard
  non-entity roles such as `DimmingControl`) or `unresolved_function_role`
  instead of the generic `insufficient_supported_entity_metadata`.
- Bump the mapping revision (now 7) so imported projects are re-planned.

## 0.1.14

- Split several distinct actuator outputs (e.g. multiple DALI circuits, or
  several air-conditioners) sharing one installer name prefix into their own
  entities by proven actuator channel, instead of refusing the whole
  shared-name group as an ambiguous duplicate command role. Only individually
  distinct, individually-proven channels are split out; a command or optional
  role address without a single proven channel, or two that resolve to the
  same channel, is still never guessed.
- Recognise the installer `<unit>-Climate-SW/-MODE/-FAN(-FB)` convention seen
  on real air-conditioner exports and map it to a `climate` entity built from
  on/off, controller-mode (DPT 20.105) and fan-speed (DPT 5.001) addresses.
  HA's climate schema does not require a temperature pair, unlike the existing
  ETS-Function climate path, so a bare on/off pair with no proven mode or fan
  channel is left as a plain switch rather than a control-less climate entity.
  A non-standard fan/mode datapoint (observed as a raw byte-count 5.010 on
  some real exports, inconsistent with the 5.001 percentage HA expects) is
  left unmapped rather than guessed.
- Bump the mapping revision (now 6) so an already-imported project is
  re-planned on upgrade.

## 0.1.13

- Recognise the `Command` / `Status` (and `Brightness Command` /
  `Brightness Status`, plus the Chinese `指令` / `亮度指令`) group-address
  label convention alongside `開關` / `狀態`, so a dimmable channel exported
  with those labels maps to a single `light` instead of an unpaired `switch`,
  `binary_sensor` and `sensor` with the brightness-command address dropped.
  The exact-datapoint-type guard is unchanged: a `- Command` label that does
  not carry a 1.001 datapoint still blocks the whole name prefix rather than
  mismapping it.
- Bump the mapping revision (now 5) so an already-imported project is
  re-planned on upgrade.

## 0.1.12

- Include Nick's opt-in, reversible HACS 2.0.5 REXLiTE icon repair tool.
  It verifies the official frontend files, preserves the original brand icon,
  updates gzip copies and backs up files for restoration. Run it explicitly
  on the target host; updating the integration does not apply this repair.
- Recognise the `Brightness` / `Value` and `Color` / `Colour` group-address
  label spellings as the same abbreviated roles as `VAL` / `CT` (feedback
  variants included). The exact-datapoint-type guard is unchanged, so a
  `Value` address carrying a temperature datapoint (an air-conditioner
  setpoint) is not read as light brightness.
- Treat an abbreviated channel with a proven brightness or colour-temperature
  address as a dimmable `light` even when the terse installer name carries no
  light word; a channel that proves only on/off stays a `switch`.
- Pair a colour-temperature channel that uses DPT 5.001 (relative percentage)
  as well as DPT 7.600 (absolute kelvin), emitting the matching
  `color_temperature_mode`; drop a feedback address that disagrees with the
  command's encoding instead of pairing it.
- Accept a proven on/off feedback address that a DPT 1.002 (Bool) logic-block
  listener also subscribes to, as long as a Switch or State object drives it
  and the same producing actuator channel is proven.
- Map an "…-FB" group address that has an exact 1-bit status datapoint
  (1.001/1.011) and no communication object at all as a read-only
  `binary_sensor`; a writable object on the address still overrides the name.
- Bump the mapping revision (now 4) so reimporting an already-imported
  project applies the new rules. After upgrading and fully restarting Home
  Assistant, upload the original ETS project again in MAX’Is.

## 0.1.11

- Map the shade group-address labels `Close` (DPT 1.008 up/down), `Step`
  (DPT 1.007 step/stop) and `POS` (DPT 5.001 absolute position) to a single
  `cover`, alongside the existing `Up/Down` / `Stop/Step` / `Position`
  convention. The exact-datapoint-type guard still rejects a label that does
  not carry its role's datapoint type, so an impulse-relay `Close`/`Open`
  pair (DPT 1.001) is not turned into a cover.
- Bump the mapping revision so reimporting an already-imported project after
  upgrading and restarting Home Assistant applies the new cover mapping.

## 0.1.10

- Pair exact SW/SW-FB, VAL/VAL-FB and CT/CT-FB addresses using matching
  actuator-channel metadata, DPTs and communication-object flags. Combine
  supported light control and feedback into one entity.
- Resolve compatible switch/status feedback declarations only with proven
  channel evidence; preserve incompatible or incomplete mappings for review.
- Recover explicit scene numbers from verified ETS sender-application parameter
  layouts. Unsupported or protected layouts remain available for manual review.
- Replan previously imported files when the mapping revision changes, while
  preserving manual YAML and transactional recovery.
- Reversibly disable superseded managed entities after verification, preserving
  registry customizations; exclude restored registry ghosts from loaded counts.

## 0.1.9

- Support bounded 100 MiB ETS transfers with chunk retries, owner checks,
  SHA-256 verification and temporary-file cleanup.
- Add validated manual KNX YAML deployment with preflight checks and rollback.
- Preserve compatibility with Home Assistant 2026.1 and newer.

## 0.1.8

- Fix ETS upload failing with `Unknown error` during capability preflight:
  use Home Assistant's official WebSocket administrator decorator for all four
  KNX commands instead of calling a nonexistent connection method.
- Preserve administrator-only access before starting any import or deployment.
- Test the actual Home Assistant WebSocket dispatcher, administrator and denied
  access, schema validation, import errors and retries across the supported
  2026.1+ compatibility matrix.
- Restart Home Assistant after updating to load the corrected command handlers.

## 0.1.7

- Reconnect when the heartbeat worker fails; cancel and await pending requests
  before reconnecting or stopping so old requests cannot cross cloud sessions.
- Bound cloud writes, local stream backpressure, and stream shutdown; cover
  recovery and cleanup with real WebSocket fault-injection tests.
- Add administrator-only capability, verified ETS import, YAML deployment, and
  deployment-status WebSocket commands for one-upload KNX provisioning.
- Validate file fingerprints and actual KNX schemas, preserve manual YAML/UI
  entities, and transactionally activate a managed package with rollback.
- Verify effective configuration and registered entity states after reload;
  expose skipped mappings and unavailable state counts separately.
- Support automatic KNX deployment on every stable Core release from 2026.1.0:
  legacy address-format identities on 2026.1-7, stable native identities on
  2026.8, and custom identities for new deployments on 2026.9+.
- Preserve canonical identity metadata across Core upgrades and honor official
  registry migrations. Reject conflicting/duplicate identities and unsafe legacy
  address-format changes before changing YAML. Preserve nested manual RGB GAs.
- Support pre-May tuple KNX entity identifiers and avoid normalizing existing
  KNX schemas twice when preserving manual lights or climate entities.
- Report Core/schema incompatibility in capability preflight; the integration's
  minimum stays Core 2026.1.0.
- Restart Home Assistant after installing this release to register the new
  commands. Entry reload alone does not load newly installed integration code.

## 0.1.6

- Classify rejected service credentials separately from temporary network
  failures, stop permanent retry loops, and start Home Assistant reauthentication.
- Validate stored credentials before runtime setup while preserving Home
  Assistant's bounded setup retry for boot-time network unavailability.
- Distinguish a healthy preconfigured connection awaiting user activation from
  an active cloud service, without changing the stable service identity.
- Preserve the same authenticated agent identity across reboot and DHCP address
  changes, and re-publish the current LAN endpoint after connectivity returns.
- Redact the service identity, activation credential, and local Home Assistant
  address from diagnostics, and clean up runtime tasks during unload.

## 0.1.5

- Detect the current Home Assistant host LAN IPv4 address and report it with
  the stable tunnel agent ID.
- Reject loopback, public, link-local, and Docker bridge addresses so stale
  `127.0.0.1` and `172.17.0.1` values are never published as IPC endpoints.
- Re-publish tunnel metadata when the LAN IP changes, allowing the operation
  platform and mobile app to reconcile a moved IPC without re-pairing.

## 0.1.4

- Add compliant 256x256 and 512x512 local brand icons for supported Home
  Assistant versions.
- Consistently describe the customer-facing feature as REXLiTE AI Cloud
  Service in Traditional Chinese and English.
- Preserve existing configurations by keeping the internal service-setting
  schema unchanged.
- Add regression coverage for customer-facing cloud-service terminology.

## 0.1.3

- Rename the integration and setup experience to REXLiTE AI.
- Simplify activation by using the managed REXLiTE gateway and local Home
  Assistant defaults.
- Add local brand assets for Home Assistant 2026.3 and newer.
- Strengthen product-copy, JSON, brand-asset, and release validation checks.

## 0.1.2

- Recreate the authenticated tunnel session whenever a user enables or disables remote administration.
- Close all requests and streams from the previous access mode before reconnecting.
- Preserve health-only monitoring while remote administration is disabled.

## 0.1.1

- Fix dedicated-host Home Assistant pages remaining in a loading state.
- Close completed HTTP streams using RFC-compatible `HEAD`, `Content-Length`, and chunked response framing while preserving WebSocket upgrades.
- Prevent completed remote page requests from accumulating as active tunnel streams.

## 0.1.0

- Add HACS installation support for the REXLiTE Home Assistant integration.
- Support Home Assistant OS, Supervised, Container, and Core installations.
- Add connection status, automatic recovery, and user-manageable settings.
- Add Traditional Chinese and English localization.
- Add automated validation and release checks.
