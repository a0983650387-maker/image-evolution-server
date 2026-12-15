# image-evolution-server（v2）

24 小時圖片接收伺服器：觀眾手機 → Canva 上傳網站 → Render Flask 伺服器 → 持久化儲存 → Processing 4 自動下載 → 影像演化。

## v2 修正了什麼（部署前請用這版）
1. **API_KEY 真的能用**：v1 的 Processing 範例不會帶 `X-API-Key`，一旦在 Render 設定 `API_KEY`，Processing 就會被擋在門外。v2 的 sketch 會正確帶 header，而且 `/image/<檔名>` 也一併保護，陌生人不能列出、下載或 ack 掉觀眾圖片。
2. **HEIC 與大圖**：iPhone 的 HEIC 照片 v1 會直接被拒。v2 的上傳頁與 Canva 程式會先在瀏覽器把 HEIC／超過 8 MB 的圖轉成 JPG（順便移除 EXIF/GPS、校正旋轉）；一般 JPG/PNG 原封不動上傳，保留原始雜訊。
3. **壞圖不會卡住隊列**：伺服器會驗證圖片內容（不只看副檔名）與像素上限；Processing 遇到連續失敗的圖會跳過（不 ack、不遺失），不會整場卡在第一張壞圖。
4. **zip 不再多包一層**：解壓縮後 `app.py` 就在最外層，直接把全部檔案拖進 GitHub repo 即可。
5. Processing 下載的圖會在本機 `data/incoming/` 留一份備份。

## 端點
- `GET /health` → `{"status":"online"}`
- `GET /` → 測試上傳頁
- `POST /upload`（form field: `image`）→ `{"ok":true,"id":1,"filename":"...","url":"/image/..."}`
- `GET /api/pending` → 尚未被 Processing 取走的圖片清單（設了 `API_KEY` 時需帶 header）
- `GET /image/<filename>` → 下載圖片（同上）
- `POST /api/ack/<id>` → 標記已接收（同上）

## 本機測試
```bash
pip install -r requirements.txt
python app.py
# 開 http://localhost:5000/health 與 http://localhost:5000/
```

## 部署到 Render（需要你的帳號）
1. 把這個資料夾的**全部檔案**推上 GitHub，repo 名稱 `image-evolution-server`（`app.py` 必須在 repo 最外層）。
2. Render → New → Web Service → 連接該 repo。
   - Build Command: `pip install -r requirements.txt`
   - Start Command: `gunicorn app:app`
   - 或直接用本專案的 `render.yaml`（Blueprint，預設付費 starter + 1 GB Disk）。
3. 先免費測試：Instance Type 選 Free，環境變數 `UPLOAD_DIR=uploads`、`DB_PATH=uploads.db`、`MAX_UPLOAD_MB=12`。
4. 正式展出：升級付費方案、加 Persistent Disk（Mount Path `/var/data`，1 GB 起），環境變數改為：
   - `UPLOAD_DIR=/var/data/uploads`
   - `DB_PATH=/var/data/uploads.db`
   - `MAX_UPLOAD_MB=12`
   - `ALLOWED_ORIGINS=https://你的Canva網站網址`（多個用逗號分隔；留空 = 允許任何來源，僅供測試）
   - `API_KEY=`自己設一串長密碼，Processing sketch 裡填同一串
5. 部署後測試 `https://你的服務.onrender.com/health`

## Canva
把 `canva-upload-snippet.js` 裡的 `SERVER` 改成 Render 網址，貼進 Canva AI 網站的上傳程式。

## Processing 4
開 `processing/ImageEvolutionClient/ImageEvolutionClient.pde`，把 `SERVER` 改成 Render 網址、`API_KEY` 填與 Render 相同的值。每 5 秒輪詢 `/api/pending`，下載新圖到 `data/incoming/` 後呼叫 `/api/ack/<id>`。在 `pollServer()` 的 TODO 處接你的演化運算。

## 注意
- Render 免費 Web Service 閒置會休眠，第一次請求要等喚醒；24 小時展場請用付費方案。
- 上傳限制預設 12 MB、4000 萬像素，只接受 png/jpg/jpeg/gif/webp/bmp；HEIC 由上傳端先轉 JPG。
