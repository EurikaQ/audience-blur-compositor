# Audience Blur Compositor
**演唱會客席模糊一鍵合成工具 / ライブ客席ぼかし合成ツール / Concert Fancam Audience Blur Tool**

一款專為 4K 60fps 直拍影片設計的 Windows 本機桌面工具：整合 **SAM 2.1 AI 點選追蹤** 與 **FFmpeg + NVIDIA NVENC 高速合成**，一鍵完成「清晰偶像＋柔和客席模糊」，直接輸出 **X (Twitter) 4K 60fps** 與 **TikTok 1080p 60fps** 成品。

---

## ✨ 主要功能 / Features / 主な機能

- **內建 AI 點選追蹤（SAM 2.1）**：直接於預覽畫面左鍵點選偶像（保留）、右鍵點選客席（排除），支援多位成員同時追蹤與雙向全片串流追蹤，**免安裝其他摳圖軟體**，也相容 Sammie-Roto 2 / DaVinci Magic Mask 匯出的黑白遮罩。
- **高效 4K 60fps 客席模糊管線**：`maskedmerge` 原生 YUV 合成（零色偏、無色度滲色）、1/4 解析度奶油散景加速、遮罩羽化、擴張／收縮、客席微壓暗與飽和度調整。
- **自動 HDR → Rec.709 SDR 色調映射**：自動偵測 iPhone / 相機直出 10-bit HLG / PQ / BT.2020 HDR 影片並套用 Hable 色調映射，避免輸出發灰。
- **NVIDIA NVENC 一鍵雙輸出**：支援 X 4K60（H.264 / HEVC `hvc1`）、TikTok 1080p60，以及單次濾鏡 `split` 同步雙輸出，音軌自動無損 `copy` 或轉 AAC 320kbps。
- **即時單幀預覽與 100% 檢視**：記憶體直讀零暫存檔，支援「成品 / 原片 / 遮罩疊加 / 純遮罩」切換與 100% 滾輪縮放檢視髮絲邊緣。
- **多語言介面**：右上角即時切換 **繁體中文 / 日本語 / English**。

---

## 💻 系統需求 / Requirements / 動作環境

- **作業系統**：Windows 10 / 11 (64-bit) 或 **macOS（Apple Silicon M1–M4 推薦）**
- **Python**：3.10 – 3.13（Windows 安裝時請勾選 `Add python.exe to PATH`）
- **硬體加速**：
  - **Windows**：NVIDIA RTX 系列（CUDA AI 追蹤 + NVENC 硬體編碼）
  - **macOS**：Apple Silicon M1/M2/M3/M4（Apple Metal MPS AI 加速 + VideoToolbox 硬體編碼，建議 16GB+ 記憶體）
  - **無獨顯環境**：自動退回 CPU 軟體編碼（`libx264`）與 CPU 推論
- **FFmpeg**：自動偵測系統 PATH / Homebrew，或直接將 `ffmpeg` 與 `ffprobe` 放進專案內的 `bin/` 資料夾（最優先使用）

---

## 🚀 安裝與啟動（繁體中文）

### Windows
1. 下載並解壓縮本專案資料夾。
2. 第一次使用雙擊 **`install.bat`**（自動建立 `.venv`、偵測 NVIDIA 顯卡並安裝 PySide6、PyTorch CUDA 與 SAM 2.1）。
3. 安裝完成後，以後直接雙擊 **`start.bat`** 即可啟動！

### macOS (MacBook)
1. 下載並解壓縮本專案資料夾，在終端機切進專案目錄。
2. 第一次使用執行：`chmod +x install_mac.sh start_mac.sh && ./install_mac.sh`（自動透過 Homebrew 確認 FFmpeg、建立 `.venv` 並安裝支援 Apple MPS 的 PyTorch）。
3. 安裝完成後執行：`./start_mac.sh` 即可啟動！

### 使用流程
1. 拖入你的 **原片**（MP4 / MOV）。
2. 點擊 **「🎯 啟用畫布點擊標記偶像」** → 左鍵點偶像（綠點 `+`）、右鍵點背景（紅點 `-`），即時預覽青綠色遮罩；多位成員可點 **`+ 成員`**。
3. 按 **「✨ 開始 AI 追蹤並生成遮罩」**（首次使用該模型大小會自動從 HuggingFace 下載權重一次）。
4. 追蹤完成後會自動載入遮罩並顯示模糊成品預覽，微調模糊強度／羽化／客席壓暗後，按 **「開始合成輸出」** 即可完成！

---

## 🚀 インストール＆使い方（日本語）

- **Windows**：初回のみ `install.bat` をダブルクリック → 次回以降は `start.bat` で起動。
- **macOS (Apple Silicon 推奨)**：ターミナルで `chmod +x install_mac.sh start_mac.sh && ./install_mac.sh` → 次回以降は `./start_mac.sh` で起動（VideoToolbox + Apple MPS 自動対応）。
- 起動後、右上の言語メニューで **「日本語」** に切り替えられます。
- 元動画をドロップ → **「キャンバスで推しをクリック指定」** で人物をクリック → **「AI 追尾＆マスク自動生成」** → ぼかし量を調整して **「合成・書き出し開始」**！

---

## 🚀 Quick Start (English)

- **Windows**: Double-click `install.bat` once, then launch anytime with `start.bat`.
- **macOS (Apple Silicon recommended)**: Run `chmod +x install_mac.sh start_mac.sh && ./install_mac.sh`, then launch with `./start_mac.sh` (auto VideoToolbox + Apple MPS).
- Switch to **English** in the top-right language selector.
- Drop your source video → enable **Click-to-Mark Subject** → left-click idol(s) / right-click background → **Start AI Tracking** → adjust blur/feather/dimming → **Start Render**.

---

## ❓ 常見問題 / Troubleshooting

- **出現「NVENC 驅動版本不符」提示**：
  代表系統 PATH 中的新版 FFmpeg 要求較新的 NVIDIA 驅動。請更新 NVIDIA 顯卡驅動，或將相容版本的 `ffmpeg.exe` 與 `ffprobe.exe` 放入本專案的 `bin\` 資料夾（或在右上角「⚙ FFmpeg 設定」手動指定路徑）。
- **第一次點擊 AI 追蹤會稍等幾秒**：
  首次選用某個 SAM 2.1 模型大小時，會自動從 HuggingFace 下載權重並快取於本機，之後就會秒開。
