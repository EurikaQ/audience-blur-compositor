# Audience Blur Compositor

**ライブ客席ぼかし合成ツール / 演唱會客席模糊一鍵合成工具 / Concert Fancam Audience Blur Tool**

[日本語](#日本語) | [繁體中文](#繁體中文) | [English](#english)

---

<a id="日本語"></a>
## 🇯🇵 日本語

4K 60fps 縦動画（推しカメラ・ライブ撮影動画）向けのローカルデスクトップツールです。  
**SAM 2.1 AI 人物追尾** と **FFmpeg ハードウェアエンコード（NVIDIA NVENC / Apple VideoToolbox）** を統合し、「クリアな人物＋自然な客席ボケ」をワンクリックで **X (Twitter) 4K 60fps**・**TikTok 1080p 60fps** 用に書き出せます。

### ✨ 主な機能
- **内蔵 AI クリック追尾（SAM 2.1）**：プレビュー画面上で左クリック（残す人物）・右クリック（除外する背景）を指定するだけで自動ロト追尾。複数メンバーの同時追尾や動画途中からの双方向追尾にも対応し、外部ロトソフト不要（既存の白黒アルファマスク動画の読み込みにも対応）。
- **高速 4K 60fps 客席ぼかしパイプライン**：`maskedmerge` によるネイティブ YUV 合成（色ズレ・色滲み防止）、1/4 解像度ガウスぼかしによる自然なボケ味、境界フェザー、マスク拡張／収縮、背景トーンダウン・彩度調整に対応。
- **自動 HDR → Rec.709 SDR トーンマッピング**：iPhone やカメラ直出しの 10-bit HLG / PQ / BT.2020 HDR 動画を自動検出し、Hable トーンマッピングで白飛び・白濁を防いで自然な Rec.709 に変換。
- **ハードウェア加速＆SNS 同時書き出し**：Windows は **NVIDIA NVENC**、MacBook（Apple Silicon）は **Apple VideoToolbox** を自動選択（非対応環境では CPU 自動フォールバック）。X 4K60（H.264 / HEVC `hvc1`）と TikTok 1080p60 の同時 2 系統出力、音声の無劣化コピー（非互換時は AAC 320kbps 自動変換）に対応。
- **リアルタイム単フレームプレビュー＆100% 細部確認**：一時ファイルを書かずにメモリ直読でプレビュー。「合成結果 / 元動画 / マスク重ね / マスクのみ」切替と 100% ズームで髪や輪郭の馴染みを確認可能。
- **多言語 UI**：右上のメニューから **日本語 / 繁體中文 / English** を再起動なしで即時切替。

### 💻 動作環境
- **OS**：Windows 10 / 11 (64-bit) または macOS（Apple Silicon M1–M4 推奨）
- **Python**：3.10 – 3.13（Windows はインストール時に `Add python.exe to PATH` をチェック）
- **GPU（推奨）**：
  - Windows：NVIDIA RTX シリーズ（CUDA AI 追尾 + NVENC）
  - macOS：Apple Silicon M1/M2/M3/M4（Apple Metal MPS + VideoToolbox、メモリ 16GB 以上推奨）
- **FFmpeg**：システム PATH / Homebrew から自動検出、またはプロジェクト内の `bin/` フォルダに `ffmpeg`・`ffprobe` を配置（最優先で使用）

### 🚀 インストール＆使い方
- **Windows**：フォルダを展開 → 初回のみ **`install.bat`** をダブルクリック → 次回以降は **`start.bat`** で起動。
- **macOS**：ターミナルで `chmod +x install_mac.sh start_mac.sh && ./install_mac.sh` → 次回以降は **`./start_mac.sh`** で起動。
- 起動後、右上の言語メニューで **「日本語」** に切り替えられます。

1. 右側に **元動画**（MP4 / MOV / MKV）をドラッグ＆ドロップ。
2. **「🎯 画面で人物をクリック指定」** をオンにし、左のプレビューで人物を左クリック（緑 `+`）、背景を右クリック（赤 `-`）して即時マスクを確認（複数人は **`+ 追加`**）。
3. **「✨ AI 追尾＆マスク自動生成」** をクリック（初回のみ選択した SAM 2.1 モデルを自動ダウンロード）。
4. 追尾完了後に合成プレビューが自動表示されるので、ぼかし強度・フェザー・背景トーンダウンを調整して **「合成・書き出し開始」**！

### 💡 追尾精度を上げるコツ（Tips）
- **ペンライト・マイク・うちわなど手持ちアイテムもくっきり残す**：
  - マイク等の小さなアイテムは、同じ「人物 1」のままアイテム上を **左クリック (`+`)** で追加できます。
  - うちわ・タオル・大きく振るペンライト等は **`+ 追加`** で別ターゲット（人物 2）として指定すると、色や動きが違っても途切れにくく、書き出し時に自動で 1 枚のマスクへ統合されます。
- **途中で隠れたり振り向いて外れそうな場合**：シークバーをクリック（または `-1f / +1f` でコマ送り）して該当フレームへ移動し、左クリック (`+`) / 右クリック (`-`) で補強してから全編追尾すると安定します。
- **全編追尾前にぼかし具合を確認**：マークモードで人物をクリックした直後でも、上部の **`合成結果`** やぼかし・フェザーのスライダーを動かせば、その場で即座に仕上がりイメージを確認できます。

### 🔄 旧バージョンからのアップデート方法
- **ZIP 版をご利用の方**：最新版の ZIP をダウンロードし、**既存のフォルダへ上書き展開するだけ**で完了です（`.venv`・`bin`・`settings.json` はそのまま維持されるため、**`install.bat` の再実行や PyTorch / AI モデルの再ダウンロードは不要**です）。展開後はそのまま `start.bat`（Mac は `./start_mac.sh`）で起動してください。
- **Git 版をご利用の方**：フォルダ内で `git pull` を実行するだけで更新できます。

### ❓ トラブルシューティング
- **「NVENC ドライバ不一致」と表示される場合**：PATH 上の最新 FFmpeg（9.x 等）が新しい NVIDIA ドライバ（610+）を要求しています。そのままでも **自動で CPU エンコード（`libx264`）に切り替わって書き出し可能**ですが、NVENC 高速化を使いたい場合は ① NVIDIA ドライバを更新、または ② 互換性の高い FFmpeg 7.1.1（`winget install Gyan.FFmpeg --version 7.1.1`）を導入／`bin/` フォルダへ配置してください。

---

<a id="繁體中文"></a>
## 🇹🇼 繁體中文

一款專為 4K 60fps 直拍影片設計的本機桌面工具：整合 **SAM 2.1 AI 人物追蹤** 與 **FFmpeg 硬體加速編碼（NVIDIA NVENC / Apple VideoToolbox）**，一鍵完成「清晰主角＋柔和客席模糊」，直接輸出 **X (Twitter) 4K 60fps** 與 **TikTok 1080p 60fps** 成品。

### ✨ 主要功能
- **內建 AI 點選追蹤（SAM 2.1）**：於預覽畫面左鍵點選人物（保留）、右鍵點選背景（排除），支援多位人物同時追蹤與雙向全片串流追蹤，免開外部摳圖軟體，亦相容既有黑白遮罩影片。
- **高效 4K 60fps 客席模糊管線**：`maskedmerge` 原生 YUV 合成（零色偏、無色度滲色）、1/4 解析度奶油散景加速、遮罩羽化、擴張／收縮、背景微壓暗與飽和度調整。
- **自動 HDR → Rec.709 SDR 色調映射**：自動偵測 iPhone / 相機直出 10-bit HLG / PQ / BT.2020 HDR 影片並套用 Hable 色調映射，避免輸出發灰。
- **跨平台硬體編碼與一鍵雙輸出**：Windows 自動使用 **NVIDIA NVENC**、macOS 自動使用 **Apple VideoToolbox**（無硬體加速時自動退回 CPU）；支援 X 4K60（H.264 / HEVC `hvc1`）與 TikTok 1080p60 單次濾鏡同步雙輸出，音軌自動無損複製或轉 AAC 320kbps。
- **即時單幀預覽與 100% 檢視**：記憶體直讀零暫存檔，支援「成品 / 原片 / 遮罩疊加 / 純遮罩」切換與 100% 滾輪縮放檢視髮絲邊緣。
- **三語即時切換**：右上角免重開切換 **繁體中文 / 日本語 / English**。

### 💻 系統需求
- **作業系統**：Windows 10 / 11 (64-bit) 或 macOS（Apple Silicon M1–M4 推薦）
- **Python**：3.10 – 3.13（Windows 安裝時請勾選 `Add python.exe to PATH`）
- **硬體加速**：Windows 推薦 NVIDIA RTX（CUDA + NVENC）；macOS 推薦 Apple Silicon（MPS + VideoToolbox，16GB+ 記憶體）
- **FFmpeg**：自動偵測 PATH / Homebrew，或放入專案 `bin/` 資料夾（最優先）

### 🚀 安裝與使用
- **Windows**：解壓縮 → 第一次雙擊 **`install.bat`** → 以後雙擊 **`start.bat`** 啟動。
- **macOS**：終端機執行 `chmod +x install_mac.sh start_mac.sh && ./install_mac.sh` → 以後執行 **`./start_mac.sh`** 啟動。

1. 拖入 **原始影片**（MP4 / MOV / MKV）。
2. 點擊 **「🎯 點擊畫布標記人物」** → 左鍵點人物（綠 `+`）、右鍵點背景（紅 `-`）即時看青綠色遮罩；多位人物可點 **`+ 新增`**。
3. 按 **「✨ 開始 AI 追蹤並生成遮罩」**（首次使用該模型大小會自動下載權重）。
4. 追蹤完成自動載入成品預覽，微調模糊／羽化／壓暗後按 **「開始合成輸出」** 即可！

### 💡 追蹤與操作小技巧（Tips）
- **保留手上拿的麥克風、手燈、應援扇／毛巾**：
  - 體積較小且緊貼手部的物品（如麥克風），可直接在「人物 1」下用 **左鍵 (`+`)** 點擊併入遮罩。
  - 體積較大、發光或大幅揮動的物品（如應援扇、毛巾、手燈），建議按 **`+ 新增`** 另建一個對象（人物 2）單獨標記，追蹤更穩且輸出時會自動合併成同一張保留遮罩。
- **途中被擋住或轉身補點**：直接點擊時間軸任意位置（或用 `-1f / +1f` 逐幀微調）跳到該影格補點 `+` / `-`，再按開始 AI 追蹤即可自動重新鎖定。
- **追蹤前先看模糊成品**：標記完單幀後，就能直接切換上方 **`成品`** 並拖動模糊／羽化／微壓暗滑桿即時預覽效果，不用等整支影片追完！

### 🔄 舊版本升級方式
- **使用 ZIP 下載版**：下載最新版壓縮檔，**直接解壓縮並覆蓋原本的資料夾**即可（原有的 `.venv`、`bin`、`settings.json` 都會完整保留，**不需要重跑 `install.bat` 或重新下載 PyTorch 與 AI 權重**）。覆蓋完成直接雙擊 `start.bat`（Mac 執行 `./start_mac.sh`）啟動！
- **使用 Git 版**：在專案資料夾執行 `git pull` 即可完成更新。

---

<a id="english"></a>
## 🇺🇸 English

A lightweight desktop tool for 4K 60fps vertical concert fancams, combining **SAM 2.1 interactive AI tracking** with **FFmpeg hardware encoding (NVIDIA NVENC / Apple VideoToolbox)** to produce crisp subjects with creamy blurred audiences — ready for **X (Twitter) 4K 60fps** and **TikTok 1080p 60fps**.

### ✨ Features
- **Built-in SAM 2.1 Click-to-Track**: Left-click subjects to keep, right-click background to exclude. Supports multi-subject tracking and bidirectional streaming inference (no massive temp JPEG folders), while also accepting external B&W alpha matte videos.
- **Fast 4K 60fps Compositing Pipeline**: Native YUV `maskedmerge` (zero chroma bleed), 1/4-res Gaussian bokeh upscaling, smooth mask feathering, expand/erode, background dimming & saturation control.
- **Auto HDR → Rec.709 SDR Tone Mapping**: Automatically detects 10-bit HLG / PQ / BT.2020 HDR footage from phones/cameras and applies Hable tone mapping so exports never look washed out.
- **Cross-Platform Hardware Encoding & Dual Export**: Auto-selects **NVIDIA NVENC** on Windows, **Apple VideoToolbox** on macOS, or CPU fallback. One-click dual export for X 4K60 (H.264 / HEVC `hvc1`) and TikTok 1080p60 with lossless audio copy (or auto AAC 320kbps fallback).
- **Live Frame Preview & 100% Detail Inspection**: Zero-disk pipe preview with Composite / Source / Mask Overlay / Mask Only views and 100% zoom/pan for hair-edge inspection.
- **Multilingual UI**: Instant switching between **Japanese / Traditional Chinese / English**.

### 💻 Requirements
- **OS**: Windows 10 / 11 (64-bit) or macOS (Apple Silicon M1–M4 recommended)
- **Python**: 3.10 – 3.13 (`Add python.exe to PATH` on Windows)
- **GPU (Recommended)**: NVIDIA RTX (CUDA + NVENC) on Windows, or Apple Silicon (MPS + VideoToolbox, 16GB+ RAM) on macOS
- **FFmpeg**: Auto-detected from PATH / Homebrew, or drop `ffmpeg` + `ffprobe` into `bin/` (highest priority)

### 🚀 Quick Start
- **Windows**: Extract → double-click **`install.bat`** once → launch anytime with **`start.bat`**.
- **macOS**: Run `chmod +x install_mac.sh start_mac.sh && ./install_mac.sh` → launch anytime with **`./start_mac.sh`**.

1. Drop your source video (MP4 / MOV / MKV).
2. Enable **Click Canvas to Mark Subject** → left-click subject(s) (`+`) / right-click background (`-`) to preview the live mask.
3. Click **Start AI Tracking & Generate Matte** (downloads the selected SAM 2.1 weights on first use).
4. Fine-tune blur, feather, and dimming in the live composite preview, then click **Start Render**.

### 💡 Tips for Best Tracking Results
- **Keeping handheld items (mic, lightstick, fan, towel) sharp**:
  - For small items close to the hand (e.g., microphones), simply left-click (`+`) on the item under the same subject.
  - For larger, glowing, or fast-moving props (e.g., lightsticks, uchiwa fans, towels), click **`+ Add`** to track them as a separate target (Subject 2) — SAM 2.1 tracks them much more reliably and all targets automatically merge into one matte.
- **Refining turns or occlusions**: Click anywhere on the timeline (or use `-1f / +1f` frame step) to add corrective `+` / `-` points on tricky frames before running full tracking.
- **Preview blur before tracking**: Right after clicking your subject in Mark Mode, switch to **Composite** and adjust Blur / Feather / Dimming to preview the exact look in real time before running full-video tracking.

### 🔄 Upgrading from an Earlier Version
- **ZIP Release users**: Download the latest ZIP and **extract/overwrite into your existing folder**. Your `.venv`, `bin/`, and `settings.json` remain untouched — **no need to re-run `install.bat` or re-download PyTorch / SAM 2.1 weights**. Just launch `start.bat` (`./start_mac.sh` on macOS).
- **Git users**: Simply run `git pull` in the project folder.


