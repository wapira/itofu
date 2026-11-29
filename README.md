# itofu（糸譜変換）

五線譜の楽譜データ（MusicXML）を入れると、弾きやすい調弦の候補1〜3案と、糸譜(箏の楽譜)が自動で出てくるWebアプリ。
PDF・PNGを読み取り、原本と五線譜を見比べて修正してから糸譜へ変換する確認・編集機能も試作しています。
58ハッカソン2026（テーマ「ito」）の作品です。

- **ペルソナ**：部活でJ-POPを弾きたいけど、五線譜を箏の楽譜に書き直すのが大変な人
- **使い方**：MusicXMLをアップロード → 調弦の候補1〜3案（そのまま／バランス／押し手ゼロ）から選ぶ → その調弦に合わせた糸譜が表示される
- **PDF・PNGのとき（バックエンド実装済み・画面統合はこれから）**：PDF・画像をアップロード → 読み取った五線譜を原本と見比べて確認・修正 → 調弦の候補1〜3案 → 糸譜

## 担当

| 担当 | 内容 |
|---|---|
| フロント担当 | 画面（確認画面を含む） |
| 解析担当 | ① 楽譜認識の呼び出し、② 解析、④ 整形、API |
| アルゴリズム担当 | ③ アルゴリズム、Docker環境（Audiverisを入れる） |


## 全体の流れ

```
MusicXML
 → ② 解析：音のリストにする
 → ③ アルゴリズム：調弦の3案と、各音の弦・押し手を決める
 → ④ 整形：フロントと約束したJSONにする
 → API：フロントに返す
 → 画面：調弦の候補と糸譜を表示する
```

① 入口（PDF・PNG → MusicXML / 音データ）と人間による確認・編集は試作実装済みです。
実行環境・API仕様・フロント担当への共有事項は、下の「PDF・PNGの読み取りと確認・編集（試作）」を参照してください。

## 技術

- フロント：Vite + Vanilla JS。確認・編集画面ではOpenSheetMusicDisplay（五線譜描画）とPDF.js（原本PDF描画）を使用
- バックエンド：Python 3.14.8、FastAPI ＋ uvicorn、music21（MusicXMLの読み込み）
- 楽譜認識：Audiveris（PDF・画像 → MusicXML。Javaのソフトをコマンドとして呼ぶ。ライセンスはAGPL）
- 環境：Docker

## フォルダ構成

```
frontend/              画面（設計は frontend/README.md）
backend/
  koto/
    constants.py       箏の定数：弦名、平調子、押し手（共有）
    schemas.py         Score / Note / Candidateなどの共通データ型
    omr.py             ① 読み取り：PDF・PNG → MusicXML・曲情報・音データ
    metadata.py        PDF文字・画像OCRから曲名・作曲者・テンポを自動補完
    filter_nonstaff.py テンポ表示の誤認識音符を位置と音符対応で除外
    verify_image.py    原本画像からタイ・音符位置を検出し、認識結果と照合
    upper_staff.py     大譜表の上段・声部を選び、時刻を保ってMusicXMLを再構成
    parse.py           ② 解析：MusicXML → 音のリスト（解析担当）
    assign.py          ③ 弦の割り当て（アルゴリズム担当）
    tuning.py          ③ 調弦の探索（アルゴリズム担当）
    grid.py            ④ 整形：音を「小節 → 拍 → 音」の3段に並べる（解析担当）
    to_json.py         ④ 整形：フロントと約束したJSONを組み立てる（解析担当）
  main.py              FastAPI：MusicXML変換・PDF/PNG読み取り・確認後の糸譜変換
  run_local.py         手元での動作確認用
  requirements.txt     使うライブラリの一覧
  samples/             テスト用の楽譜（著作権の切れた曲だけ）
  private/             J-POPのデモ曲を置く場所（GitHubには上がらない）
```

Docker環境とAPIの土台として、次のファイルを追加済みです。

- `docker-compose.yml`：バックエンド・フロントエンドの起動・ポート公開・ヘルスチェック設定
- `backend/Dockerfile`：Python 3.14.8・Java 25・Audiveris 5.11.0・日本語／英語OCRデータ・フォントの環境構築
- `backend/docker/audiveris.sh`：画面なしで楽譜認識を起動するコマンド
- `frontend/Dockerfile` / `frontend/.dockerignore`：Node.js・npm依存・Viteを含むフロント用イメージ
- `backend/.dockerignore`：イメージに含めないファイルの指定
- `backend/main.py`：CORS設定、動作確認、MusicXML変換、PDF/PNG読み取り、確認後の糸譜変換のAPI
- `.env.example`：環境変数の記入例

`schemas.py`、`parse.py`、`assign.py`、`tuning.py`、`grid.py`、`to_json.py`は実装済みです。
PDF・PNG認識の`omr.py`と確認・編集用APIも実装済みです。Audiveris・Java・OCR言語データもDockerビルド時に取得します。

部品の間のデータ型は `backend/koto/schemas.py` にあります。変更するときはバックエンドの担当者間で相談してください。

## Dockerでアプリ全体を起動する

必要なもの：Git、起動済みのDocker Desktop（またはDocker EngineとCompose）。
ホストPCへのPython・Java・Audiveris・Node.jsの個別インストールは不要です。初回ビルドにはインターネット接続が必要です。
Python 3.14.8を使い、ベースイメージもダイジェストで固定しています。
直接使うライブラリとその依存ライブラリのバージョンをbackend/requirements.txtで固定しています。
動作確認済みのプラットフォームはLinux ARM64（Apple SiliconのDocker）です。

### 初回の起動

リポジトリをcloneし、itofuフォルダで実行します。

```bash
docker compose up --build
```

- 通常画面：http://localhost:5173
- 確認・編集の試作画面：http://localhost:5173/review.html （試作コードが作業フォルダにある場合）
- APIドキュメント：http://localhost:8000/docs
- 動作確認：http://localhost:8000/api/health （`{"status":"ok"}`を返す）
- MusicXML変換：`POST /api/analyze`（`file`フィールドで送信、5MiBまで）
- PDF・PNG読み取り：`POST /api/review/recognize`。Audiveris・OCRデータはバックエンドイメージに同梱します。

backendフォルダをコンテナの/appと共有しています。Pythonコードを保存するとuvicornの
--reloadでAPIが再起動します。requirements.txtやDockerfileを変えた場合は、ライブラリを
追加したことをチームに伝えたうえで、`docker compose up --build`で作り直してください。
リロード設定は開発用です。本番公開時は別の起動設定を用意してください。

フロントのソースとnpm依存はイメージに含めています。フロントのファイルを変更した場合は再ビルドが必要です。ホストのnode_modulesや.envはイメージにコピーしません。

### Windowsで起動する・改行エラーを防ぐ

Docker DesktopをLinuxコンテナモードで起動し、PowerShellでリポジトリのフォルダへ移動して実行します。WindowsにJava・Audiveris・Python・Node.jsを個別インストールする必要はありません。

```powershell
docker compose up --build -d
```

通常画面は `http://localhost:5173`、APIドキュメントは `http://localhost:8000/docs` です。
`audiveris.sh` はWindows側では直接実行せず、Docker内のLinuxで実行します。

WindowsのGit設定によって `.sh` がCRLF改行になると、`/bin/sh^M: bad interpreter`、`not found`、`exec ... no such file or directory` などで起動できない場合があります。
リポジトリの `.gitattributes` で `*.sh text eol=lf` を指定し、シェルスクリプトをLFで取得するようにしています（[Git公式の改行属性の説明](https://git-scm.com/docs/gitattributes)）。さらにDockerビルド時にも、コピーした起動スクリプトのCRLF・UTF-8 BOMを取り除いてから実行します。実行権限は `COPY --chmod=755` で設定します。

CRLF改行とUTF-8 BOMを含むスクリプトを使ったDockerビルド・Audiveris起動の再現テストは成功しています。Windows実機での動作確認は未実施です。

既存の作業フォルダにCRLFのスクリプトが残っていても、更新後のDockerfileで再ビルドすればコンテナ内の実行ファイルは正規化されます。共有ブランチの変更を取り込んだあと、次を実行してください。作業途中の変更がある場合は先にコミットまたは一時退避します。

```powershell
git pull
docker compose up --build -d
```

Dockerを使わずMac上でバックエンドを起動する手順は、下の追加説明です。WindowsでDockerを使う場合はMac用の `/Applications/...` パスを設定しません。

### チームの更新を取り込む

作業途中の変更はコミットするか一時退避してから、共有するブランチで実行します。

```bash
git pull
docker compose up --build -d
```

Dockerfile・依存ライブラリ・OCRデータ・フロントの変更がある場合もこの手順で更新できます。変更のないビルド工程はキャッシュを使います。更新がなければ `docker compose up -d` で起動できます。

バックエンドのPythonコードはbind mountと自動リロードで反映されます。フロントの変更だけを反映する場合は `docker compose up -d --build frontend` でも構いません。

### Dockerでの動作確認（2026-11-28）

Linux ARM64（Apple Silicon）で、両サービスのhealthcheck、PDF・PNG読み取りAPI、確認済みScoreからの糸譜生成、未確認時の拒否、従来のMusicXML変換を確認しています。PNG認識は `--network none` の一時コンテナでも確認し、認識中の追加ダウンロードやホストのAudiverisに依存しないことを検証しました。フロントのビルドと五線譜変換テスト6件もコンテナ内で通しています。

確認時のイメージサイズはバックエンド約1.26GB、フロント約564MBです（Docker表示値。ビルドキャッシュやダウンロード容量は別）。x86_64用のネイティブライブラリも同梱していますが、x86_64実機での変換テストは未実施です。認識精度を保証するテストではないので、読み取り結果の人間による確認は引き続き必要です。

### 動作確認用スクリプト

API起動中なら、別のターミナルで実行します。

```bash
docker compose exec backend python run_local.py
```

### 停止・再起動・ログ

起動中のターミナルでCtrl+Cを押すと停止します。

```bash
docker compose down
docker compose up
docker compose logs --tail=100 backend
```

`docker compose up`はフォアグラウンドで動くので、以降のコマンドは別のターミナルで実行します。

### 環境変数とフロント接続

標準設定では.envなしで起動できます。変更する場合は、リポジトリ直下で次を実行します。

```bash
cp .env.example .env
```

.envはGit管理しません。APIキーなどの秘密情報は.env.exampleに書かないでください。
Compose用の.envの値がすべて自動的にコンテナへ渡るわけではありません。
将来APIキーを追加する場合は、必要な項目だけComposeのenvironmentで渡してください。

同じPCのフロントはhttp://localhost:8000に接続します。
CORS_ORIGINSは許可するフロントのURL（スキーム・ホスト・ポート）をカンマで区切って指定します。
標準ではlocalhostと127.0.0.1の3000番・5173番を許可しています。

別のPCから同じWi-Fi経由で使う場合：

1. APIを動かすPCの.envでBACKEND_BIND_ADDRESS=0.0.0.0に変更します。
2. CORS_ORIGINSに、ブラウザで開くフロント画面のURLを追加します。
3. `docker compose up -d --build`で起動設定を反映します。
4. フロントのAPI接続先をhttp://APIを動かすPCのLAN内IPアドレス:8000に変更します。

0.0.0.0は待ち受け用の指定です。ブラウザの接続先にはLAN内IPアドレスを使います。
APIを動かすPCは起動したままにします。Wi-Fiの端末間通信制限やファイアウォールで接続できない場合があります。
この構成は開発用で、インターネットへの本番公開用ではありません。
ポートが使用中なら.envの `BACKEND_PORT`（標準8000）・`FRONTEND_PORT`（標準5173）を変更します。`FRONTEND_PORT` を変更した場合は `CORS_ORIGINS` にそのフロントURLも追加してください。Composeは `VITE_API_BASE` 未指定時、`http://localhost:<BACKEND_PORT>` をフロントへ渡します。明示した `VITE_API_BASE` がある場合は、そのポートも合わせます。

### Gitでの共同開発

各自のPCでDockerを動かし、コードは作業用ブランチとプルリクエストで共有します。
constants.py、schemas.py、requirements.txtの変更は計画どおりDiscordで一言伝えてください。
requirements.txtにDocker起動用ライブラリを追加し、main.pyに最小のAPI土台を置いています。
APIの窓口はmain.pyです。APIの形式を変更するときはフロント担当にも共有してください。
backend/privateの曲と.envはコミットしません。privateはイメージにも含めませんが、
開発時はbackend全体を共有するため自分のコンテナからは利用できます。

## 箏の基本

- 弦は13本。奥から 一 二 三 四 五 六 七 八 九 十 斗 為 巾（一番手前が巾。番号は0〜12）
- 平調子（基本の調弦）：一を0としたときの半音差 `[0, -7, -5, -4, 0, 1, 5, 7, 8, 12, 13, 17, 19]`
- 押し手：弦を押して音を上げる。弱押し（ヲ）＝半音、強押し（オ）＝全音

## API

現在のバックエンドに実装されているAPIは次の4つです。

- `GET /api/health`：動作確認。`{"status":"ok"}` を返します。
- `POST /api/analyze`：MusicXMLを`multipart/form-data`の`file`で受け取り、調弦候補・糸譜のJSONを返します（空でない5MiB以下）。
- `POST /api/review/recognize`：PDF・PNGを読み取り、編集用のScore・MusicXML・注意事項を返します。
- `POST /api/review/convert`：確認・編集したScoreを受け取り、調弦候補・糸譜のJSONを返します。

`POST /api/omr`というURLは現在実装されていません。
フロント担当は、各APIの送受信形式と接続先・CORS設定をバックエンド担当と共有してください。

### PDF・PNGの読み取りと確認・編集（試作）

原本と読み取り結果の五線譜を見比べ、人間が修正してから糸譜に変換する機能です。
既存のMusicXML変換とは別に、次の流れで動きます。

```text
PDF / PNG
 → POST /api/review/recognize
 → Score（編集用の音データ）+ MusicXML + 未認識項目・注意事項
 → フロント：原本と五線譜を表示、人間が音・休符・タイ・文字情報を修正
 → POST /api/review/convert（編集後のScore、confirmed: true）
 → 調弦候補・糸譜のJSON
```

**担当範囲と接続する場所**

- バックエンド：`backend/main.py` がAPIの窓口。`backend/koto/omr.py` がAudiverisを呼び出して認識し、既存の `parse.py` / `tuning.py` / `assign.py` / `grid.py` / `to_json.py` で解析・変換します。
- フロントエンド：APIへファイルを送り、返ってきたデータを表示・編集し、確認後のScoreを送ります。接続の見本は `frontend/src/review.js` の `request()` と2つのAPIを呼ぶ箇所です。
- 五線譜表示用のMusicXMLは、編集するたびにフロント側でScoreから作り直します（`review-notation.js`）。描画・音符の選択は `review-staff.js`、PDF表示は `review-source.js`、編集・拍数チェックは `review-model.js` が担当します。
- 確認・編集画面は `frontend/review.html`。通常の画面は `frontend/index.html` です。通常画面の `src/api.js` もmainで `POST /api/analyze` への実接続が入っています。

参考の `review.html`・`review-*`・`review.js` などのフロント試作は、今回のバックエンドAPIとは別に共有する対象です。共有ブランチでファイルが見つからない場合は、フロント担当がAPI仕様から実装するか、試作コードを別途共有してください。Dockerは作業フォルダにあるフロントコードをイメージに含めます。

**バックエンドの実行環境**

Python依存は `backend/requirements.txt` にあります。
PDF・PNGの認識には、それに加えて、**バックエンドと同じ実行環境にAudiverisのCLIとOCR言語データ（既定：jpn+eng）が必要**です。
`AUDIVERIS_BIN` でCLIの実行ファイルを指定できます。未指定の場合はPATH上の `audiveris` を使います。

現在のDockerfileにはAudiveris 5.11.0・Java 25・tessdata 4.1.0のjpn/eng・PDF用のフォントを含めます。Audiveris配布物とOCRデータはSHA-256で検証します。Java・Python・Nodeのベースイメージもダイジェストで固定しています。

公式Linux配布物のJavaアプリとARM64/x86_64用ネイティブライブラリを取り出し、対象CPU用のJavaで起動します。同梱のx86_64用ランチャー・JREは使いません。AudiverisとOCRデータのライセンス文書もイメージに残します。

Docker内では `AUDIVERIS_BIN=/usr/local/bin/audiveris`、`TESSDATA_PREFIX=/opt/tessdata` を設定済みです。Javaのヒープ上限は1認識プロセスあたり2GB（`AUDIVERIS_HEAP=2g`）で、Compose用.envから変更できます。初回はソフト・モデルをダウンロードするため、ビルドに時間がかかります。

MacアプリのパスをDockerに渡す必要はありません。Dockerを使わずホストPCで実行する場合だけ、次のように個別に環境を用意します。

ホストPCで起動する例（Audiveris・OCR言語データを別途準備したうえで実行）：

```bash
cd backend
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
# Mac版Audiverisを標準の場所へインストールした場合の例
export AUDIVERIS_BIN=/Applications/Audiveris.app/Contents/MacOS/Audiveris
python -m uvicorn main:app --host 127.0.0.1 --port 8000 --reload
```

**フロント担当に共有する接続設定**

Docker Composeでは、リポジトリ直下の **`.env`** に `VITE_API_BASE` を指定できます（省略時は `http://localhost:<BACKEND_PORT>`）。Composeがフロントコンテナへ渡します。

Dockerを使わずViteを `frontend/` から起動する場合は、設定を **`frontend/.env`** に書きます。

```env
VITE_API_BASE=http://127.0.0.1:8000
```

- `VITE_API_BASE` はバックエンドの接続先です。APIの各パスがこのURLの後ろに付きます。末尾の `/` は付けません。
- Dockerの標準環境はバックエンド8000番・フロント5173番です。別ポートを使う場合は `VITE_API_BASE` も合わせます（例：8001番なら `http://127.0.0.1:8001`）。
- 直下のCompose用 `.env` と、ホストでViteを動かす場合の `frontend/.env` は別です。DockerではComposeが明示的に環境変数を渡します。
- 環境変数を変更したら、Dockerでは `docker compose up -d` でコンテナを更新します。ホスト起動ではViteを再起動します。
- `127.0.0.1` / `localhost` は、ブラウザを使う人自身のPCです。別の人のバックエンドへ接続する場合は、そのPCのLAN内IPなどを指定します。
- バックエンドの `CORS_ORIGINS` には、**ブラウザで開くフロントのURL**を指定します。APIのURLではありません。標準設定では5173番を許可しています。5174番で動かす場合は、バックエンド起動時に `CORS_ORIGINS=http://127.0.0.1:5174,http://localhost:5174` などを指定します。

別のターミナルで、リポジトリ直下から起動します。

```bash
cd frontend
npm ci
npm run dev
```

Viteが表示したURLの `/review.html` を開きます（標準例：`http://localhost:5173/review.html`）。
フロントの確認・編集画面は実APIに接続します。認識済みJSONを読み込んで表示・編集だけを試すこともできます。

#### 1. 読み取りAPI

```text
POST /api/review/recognize
Content-Type: multipart/form-data
```

送信フィールドは `file`（PDFまたはPNGのファイル）です。空でない25MiB以下にしてください。
拡張子だけでなくファイル内容でPDF・PNGを判定します。PNGは4000万画素以下です。

フロントから送る例：

```js
const form = new FormData();
form.append('file', file);
const response = await fetch(`${API_BASE}/api/review/recognize`, {
  method: 'POST',
  body: form,
});
const result = await response.json();
if (!response.ok) throw new Error(result.detail || '読み取りに失敗しました');
```

FormDataの `Content-Type` はブラウザに設定させます。手動指定するとboundaryが欠けて受け取れない場合があります。

成功時（HTTP 200）のJSON例。`musicxml` の中身は例では省略していますが、実際には完全なXML文字列です。

```json
{
  "score": {
    "title": "曲名",
    "composer": "作曲者",
    "tempo": 80,
    "beats": 4,
    "beat_type": 4,
    "notes": [
      {
        "midi": 60,
        "measure": 0,
        "offset": 0,
        "beats": 4,
        "rest": false
      }
    ]
  },
  "musicxml": "<?xml version=\"1.0\" encoding=\"UTF-8\"?>…",
  "missing_fields": [
    "tempo"
  ],
  "warnings": [
    "自動認識の結果です。元の譜面と音符・リズム・文字を照合してください。"
  ]
}
```

- `score`：編集対象の曲情報・音データ。形式は下の「ScoreとNoteの約束」を参照。
- `musicxml`：認識直後のMusicXMLの文字列。フロントでは調号・音部記号・改行位置などの取得にも使います。編集後も自動で更新される値ではありません。
- `missing_fields`：未認識の項目名の配列（`title` / `composer` / `tempo`）。すべて認識できた場合は空配列です。
- `warnings`：注意事項の文字列配列。原本との照合、未認識項目などを伝えます。
- タイトル・作曲者を認識できなかった場合は空文字です。テンポを認識できなかった場合は仮の80 BPMになり、`missing_fields` に `tempo` が入ります。80を認識結果だと決めつけず、人間が確認できるようにしてください。

#### 大譜表は上段だけを糸譜にする

PDF・PNGはAudiverisで認識し、MusicXMLから先頭パートの `staff=1` を明示的に選びます。
上下段が1パート内にある形式と、上下が別パートになっている形式に対応します。
上段の最初の声部を使い、和音は従来どおり最高音だけを糸譜にします。下段の伴奏は含めません。
下段を削除したために音の開始位置が詰まることがないよう、MusicXMLの `backup` / `forward` を時間に変換して上段の時刻を再構成します。
上段が鳴らない区間には休符を置き、テンポ表示は演奏音にしません。これは伴奏の編曲・自動旋律判定ではありません。

`POST /api/review/recognize` の `score` と `musicxml` は、どちらも選択後の上段です。
追加の `selection` には選択元を返します（例）：

```json
{"part":"P1","partCount":1,"sourceStaffCount":2,"sourceSystemStaffCount":2,"staff":1,"voice":"1","applied":true,"policy":"upper_staff_first_voice_highest_chord","discardedNotes":12}
```

`part` / `voice` は原本MusicXMLのID、`staff` はMusicXMLと同じ1始まりです。
`sourceStaffCount` は先頭パートの段数、`sourceSystemStaffCount` は全パートを合わせた1組あたりの段数です。
`discardedNotes` は選択時に除いた音符・休符の要素数で、警告や誤認識の件数ではありません。
通常の1段譜は `applied:false` となり、従来の解析を使います。MusicXML直接入力の `/api/analyze` でも同じ上段選択を行います。

画像照合は、画像の上下の五線を対にして上段だけを検査します。上下の左端・右端が対応しない、段が省略されている、全体で3段以上ある場合は未検証の警告を返します。
単旋律でも、途中の音部記号・調号変更、段をまたぐ欠落タイ、手書き・強い歪みなどには引き続き制約があります。

#### 確認画面の警告表示

通常画面の「PDF・PNGを読み取って確認・編集」から `/review.html` を開けます。
左に原本、右に選択した上段の再現譜を表示します。不一致候補・拍数不整合は赤枠、画像を対応付けられない未検証は黄枠になり、読み取り時の注意・未認識の曲情報も表示します。
「次の要確認へ」でテキスト編集の該当小節へ移動し、タイ欠落・音高不一致・検査不能などの理由を確認できます。
画像の `noteIndex` とタイをまとめた編集用音の添字は異なるため、画像警告は小節単位で表示します。

画像警告は音を編集しただけでは消しません。原本と照合して「この小節を確認済みにする」を押すと、その小節の画像警告の枠を解除できます。
その後に音や曲情報を変更すると確認済み状態を取り消します。「ひとつ戻す」やデータ保存・読込でも警告と確認済み状態を保持します。
拍数の不整合は確認済みにしても残ります。糸譜への変換には、拍数修正と全体の確認チェックが必要です。
JSON保存の `review` は画面専用で、`/api/review/convert` に送る必要はありません。

#### タイトル・作曲者・テンポの自動補完

認識APIを呼ぶと、AudiverisのMusicXMLで欠けた曲情報を自動的に補完します。
追加のAPI呼び出しや、外部AIのキーは不要です。処理はローカルのDocker内で完結します。

1. 選択できる文字があるPDFは、Popplerで1ページ目の文字と位置を取得します。PDFの文書プロパティのTitle・Authorは曲情報として使いません。
2. 足りない項目は、原本の1ページ目で最初の五線より上をTesseract（jpn+eng）でOCRします。
3. タイトルは中央・文字の大きさ、作曲者は「作曲」「Music by」等の明示または右上の配置から候補を選びます。同程度の候補が複数ある場合は選びません。編曲者・作詞者の表示は除外します。
4. テンポは明示されたBPM、または音符単位＋数字から取り出します。画像では「＝」の左の音符形状と右の数字を別々に検査します。四分・八分・二分音符と付点1個に対応し、四分音符BPMに換算します（例：♪＝120 → 60 BPM）。

既にMusicXMLから取れた値は上書きしません。「Allegro」等の言葉や曲名から数値BPMを推測しません。
テンポが原本にない場合も `missing_fields` に `tempo` が残り、`score.tempo` の80は従来どおり仮値です。
初期テンポのみが対象です。手書き・強い傾き・複雑な配置・速度範囲（120〜132等）は自動補完できない場合があります。
補助抽出は最大30秒の追加処理枠で動き、失敗しても音符の認識結果は返します。

抽出結果は従来の `score.title` / `score.composer` / `score.tempo` に入り、返却する `musicxml` にも反映されます。
既存の確認画面はそのままこれらの値を表示できます。抽出元・注意事項も表示する場合は、追加の `metadata` を使ってください。

```json
{
  "metadata": {
    "fields": {
      "title": {
        "source": "header_ocr",
        "original_text": "曲名",
        "page": 0,
        "box": {"x": 0.4, "y": 0.05, "width": 0.2, "height": 0.03},
        "role_inferred": true,
        "needs_confirmation": true
      }
    },
    "warnings": [],
    "metronome_symbols": [],
    "corrections": []
  }
}
```

これは抜粋例です。`fields` には取得できた項目だけが入り、`source` は `musicxml` / `pdf_text` / `header_ocr` / `metronome_image` です。
`musicxml` の項目には原本の座標や `original_text` は付きません。その他の `page` は0始まり、`box` は原本1ページ目に対する0〜1の座標です。
`role_inferred` は配置などからタイトル・作曲者の役割を推定したことを示します。OCRも推定なので、いずれも `needs_confirmation: true` です。
注意事項は既存のトップレベル `warnings` にも含めます。未抽出の項目は `missing_fields` で判断してください。

テンポ表示の音符は演奏音として数えません。正規のMusicXMLの `<metronome>` 内の音符は、もともと演奏音の解析対象外です。
Audiverisがテンポ音符を冒頭の余計な演奏音1個として誤出力した場合は、次の条件が揃ったときだけ補正します。

- 原本画像で、数字付きのテンポ記号を独立検出できる。
- 最初の小節のMusicXMLに画像上の演奏音より1個多い音があり、残りの音高と横位置がすべて対応する。
- 余計な最初の音の画像上の推定位置が、五線より上のテンポ音符の位置と一致する。

補正は解析・画像照合の前に行い、返却MusicXML・Scoreの両方から除きます。`metadata.corrections` に理由を残します。
対応が曖昧・段の傾きが大きい・複数声部などの場合は勝手に削除しません。**五線の外にある音をすべて捨てる処理ではなく、加線を使う本来の音は残します。**
現在は冒頭の余計な音1個に対する保守的な補正です。対象外の誤認識は既存の要確認警告と原本で確認します。

DockerにはTesseract CLIとPopplerも同梱します。更新後は `docker compose up -d --build backend` で再ビルドしてください。
Dockerを使わない場合は、これらのCLIとjpn・engのOCRデータも同じ実行環境へ導入します。

#### 原本画像との照合（タイ・音高）

読み取り時に、Audiverisが保存した原本の二値画像をOpenCVでも検査します。
五線・音部記号・調号・臨時記号・音符位置・曲線を画像から検出し、MusicXMLと照合します。
Audiverisの音符座標・pitch・grade・slurを検出の入力には使いません。
ただし画像化・二値化はAudiverisと共通であり、別のOMRエンジンによる二重認識ではありません。

実装は `backend/koto/verify_image.py` です。認識した楽譜を勝手に修正・自動確定する処理ではなく、次の要確認候補を返します。

- 画像に同じ音高の音符をつなぐ曲線があるのに、MusicXMLにタイがない。
- 画像側の音高とMusicXMLのMIDI音高が違う（音部記号・調号・臨時記号も考慮）。
- 音符数が違う、タイの端の音を対応付けられない、認識したタイを画像で確認できない。
- 画像の音部記号・調号とMusicXMLの指定が一致しない。
- 低解像度や強い傾きなどで検査できない。**検査不能は「問題なし」にせず、未検証として返します。**

`POST /api/review/recognize` の応答には、従来の項目に加えて次の項目が入ります。

```json
{
  "suspiciousMeasures": [
    1
  ],
  "reviewIssues": [
    {
      "code": "missing_tie",
      "severity": "warning",
      "page": 0,
      "measure": 1,
      "noteIndex": 2,
      "relatedMeasure": 1,
      "message": "2小節目の3番目：画像にタイ候補がありますが、認識結果にありません。",
      "box": {
        "x": 0.43,
        "y": 0.15,
        "width": 0.02,
        "height": 0.01
      },
      "evidenceScore": 0.8
    }
  ],
  "verification": {
    "status": "partial",
    "method": "image_geometry_v1",
    "summary": {
      "imageNotes": 138,
      "checkedPitches": 136,
      "candidateTies": 18,
      "checkedTies": 14,
      "issueCount": 6
    }
  }
}
```

これは抜粋例です。`verification` の中には全件の `issues`、`suspiciousMeasures`、ページ寸法 `pages`、対象範囲 `limits` も入ります。

- `status`：`checked`＝対象の照合を実行、`partial`＝一部を照合できない、`unavailable`＝照合できない。`checked` は「正解保証」や「警告なし」を意味しません。
- `suspiciousMeasures`：要確認の小節番号、**0始まり**。拍数チェックの結果と合併して表示します。
- `reviewIssues`：個別の理由。`verification.issues` と同じ内容です。
- `page` / `measure` / `noteIndex`：すべて0始まり。不明・小節全体への指摘ではnullです。
- **`noteIndex` は読み取り直後のMusicXMLの音符・休符の順番**（最初の声部、和音は最高音）。タイをまとめた `score.notes` の添字ではありません。
- `relatedMeasure`：タイの相手側の小節番号。小節またぎの候補ではこちらにも警告を出します。
- `box`：ページ画像に対する0〜1の座標・幅・高さ。照合に使った二値画像上の位置です。原本が回転・補正されている場合は、元の写真へ重ねる際に座標変換が必要です。
- 音高不一致の `expected` / `observed`：画像側の推定MIDI音高／MusicXMLのMIDI音高。画像側も推定であり、必ず正しいとは限りません。
- `evidenceScore`：曲線の形状照合の指標です。正解確率ではありません。
- 指摘は従来の `warnings` にも日本語で要約されます。

フロント担当への接続例（`body` が読み取りAPIの応答、`data` が `musicXmlToConfirm()` の結果）：

```js
const imageIssues = body.reviewIssues ?? [];
data.suspiciousMeasures = [...new Set([
  ...(data.suspiciousMeasures ?? []),
  ...(body.suspiciousMeasures ?? []),
])];
// imageIssues の message・measure・noteIndex を確認画面の案内に使う。
```

**同梱の `/review.html` では、画像警告と拍数不一致の赤枠表示を実装済みです。別の確認画面へ統合するときも、`data.suspiciousMeasures` を描画条件に含めてください。**
APIからの情報を保存するだけでは、既存の `measureStatus()` だけを使う描画に画像警告は出ません。
画像の指摘は読み取り直後のデータに対応します。編集で音を増減した場合は、元の位置を追跡するか、指摘を解決済みとして管理します。

現在の対象は、印刷された1段譜または上下2段の大譜表の上段・単旋律、一定の音部記号・調号、8ページ以内・合計8000万画素以内です。
強い傾き・湾曲・低解像度・重嬰重変などは検査不能になる場合があります。
段・ページをまたいで**欠落した**タイの検出は対象外です。認識結果に段またぎのタイがある場合は未検証として警告します。
この対象範囲・形状検出の限界があるため、警告のない場所の正しさを保証しません。`confirmed` はこれまでどおり人間の確認後に送ります。

検証：

```bash
docker compose exec backend python -m unittest discover -s tests -v
```

合成画像で、音高・タイ・調号・臨時記号・音部記号・フォント・解像度・余計な曲線警告をテストします。
手元の「糸」のPDF・PNGでは画像上の音符138個とタイ18本を検出し、以前見落としたタイの小節も要確認に含まれることを確認しました。
正しい照合用データでは警告0件、ラ4→ソ4への変更と、タイ18本をすべて消したデータにはそれぞれ対応する警告が出ました。
これは1曲と合成画像での検証結果で、すべての譜面の検出率を保証するものではありません。
ユーザーの楽譜はリポジトリに含めていません。

#### 2. 確認後の糸譜変換API

```text
POST /api/review/convert
Content-Type: application/json
```

送信JSON例：

```json
{
  "score": {
    "title": "曲名",
    "composer": "作曲者",
    "tempo": 80,
    "beats": 4,
    "beat_type": 4,
    "notes": [
      {
        "midi": 60,
        "measure": 0,
        "offset": 0,
        "beats": 4,
        "rest": false
      }
    ]
  },
  "confirmed": true
}
```

- `score` に**人間が修正した最新のデータ**を入れます。認識直後の `musicxml` は送りません。
- `confirmed: true` は人間が原本を確認したことを示します。省略またはfalseならHTTP 400です。
- フロントの編集用ID（`_id`）や表示用の `notation` / `_notation` は送りません。
- 音・休符が1〜10,000件、音符が1件以上必要です。拍数の空白・重なりなどはバックエンドでも検査し、不備があればHTTP 422で返します。

成功時（HTTP 200）は `POST /api/analyze` と同じ最終JSONです。
具体的なJSON例・糸譜の表示規則は [frontend/README.mdの「JSONの形」](frontend/README.md#jsonの形) を参照してください。

- 最上位：`title` / `composer` / `tempo` / `time` / `candidates`。
- `time`：`{ "beats": 4, "beatType": 4 }`。**入力Scoreの `beat_type` と、出力の `beatType` は名前が異なります。**
- 各候補：`id` / `label` / `description` / `changedStrings` / `oshiCount` / `tuning` / `measures`。
- `tuning`：13本の弦の音名の配列。`measures`：小節 → 拍 → 表示要素の3段の配列。
- 表示要素には弦名 `string`、必要に応じて押し手記号 `oshi`・繰り返し `repeat`、または休符・持続 `rest`・短い休符・持続 `short` が入ります。
- 候補はA → B → Cの順です。平調子で弾けない曲にはAがなく、同じ調弦はまとめるため、**候補数は1〜3件**です。IDの連続性や3件あることを前提にしないでください。全候補を作れない場合はHTTP 422です。

#### ScoreとNoteの約束（フロント・バック共通）

Scoreの項目：

- `title` / `composer`：文字列。確認後の送信では各200文字以下。
- `tempo`：四分音符のBPM。確認後の送信では1〜4000の整数。
- `beats`：拍子の分子。1〜16の整数。
- `beat_type`：拍子の分母。1 / 2 / 4 / 8 / 16 / 32。
- `notes`：Noteの配列。
- `measure_count`：小節数。省略時は0（notesから数える）。mainで追加された項目です。
- `key_sharps`：調号の♯数（♭は負数）。省略時は0。mainで追加された項目です。

Noteの項目：

- `midi`：音高の整数0〜127。60は中央のド。休符では `null`。
- `measure`：小節番号。**0が1小節目**。確認後の送信では0〜1999。
- `offset`：小節の先頭から何拍後に始まるか。0以上、Scoreの `beats` 未満。
- `beats`：音・休符の長さ。0より大きく64拍以下。**Scoreの `beats` は拍子、Noteの `beats` は長さです。**
- `rest`：休符ならtrue、音符ならfalse。
- `tuplet` / `tuplet_n`：連符のまとまり番号と何連符か。省略時はどちらも0。mainで追加された項目です。バックエンドの型に存在しますが、現在の試作画面の五線譜表示では連符は未対応です。

時間の単位は拍子の分母に合わせます。4/4なら1拍＝四分音符、6/8なら1拍＝八分音符です。
テンポのBPMはこれとは別に四分音符基準です。
タイでつながった音は長さを合計した1件で、小節をまたぐこともあります。
休符の例は `{ "midi": null, "measure": 0, "offset": 0, "beats": 1, "rest": true }` です。

#### エラー・試作の範囲

通常の処理エラーはJSONの `detail` に説明を返します。

```json
{"detail": "原本と見比べて確認してから確定してください"}
```

- HTTP 400：空・サイズ超過・未対応形式の入力、確認済みフラグがない場合など。
- HTTP 422：認識失敗、拍数不足・音の重なりなどの不備、箏で弾けない場合など。
- HTTP 503：AudiverisのCLIが見つからない場合。
- JSONの型・必須項目などのリクエスト検証エラーもHTTP 422ですが、FastAPIが返す `detail` は配列になります。フロントでは文字列・配列の両方を表示できるようにしてください。
- 対象は一定拍子・先頭パートの上段の単旋律です。和音は既存parse.pyと同様に一番上の音だけを扱います。
- 自動認識は誤りを含みます。拍数が合っても音高・タイなどが正しいとは限らないため、人間の原本確認を挟みます。
- 現在の五線譜表示は連符など一部の長さに未対応です。表示できないデータはテキスト編集へ案内します。歌詞・強弱記号・原本と同じ余白や段組みは再現対象外です。

API起動後、接続先の `/docs` からリクエスト形式を確認できます（標準例：`http://127.0.0.1:8000/docs`）。


## 部品の間の約束

### ② → ③ 音のリスト（1音ごと）

- `midi`：音の高さ（休符はなし）
- `measure`：何小節目か（0始まり）
- `offset`：小節の中の位置（拍単位。0, 1, 1.5 など）
- `beats`：長さ（拍単位）
- `rest`：休符かどうか
- `tuplet` / `tuplet_n`：3連符などのまとまりの番号と、何連符か（連符でなければ 0）

和音は一番上の音だけ。タイでつながった音は1つにまとめる。

下の「確認画面のJSON」はmainで追加された別形式の設計案です。現行の `/api/review/*` は上記のScore / Note形式を使い、タイを合計した音データを直接受け渡します。

### ③ → ④ 調弦の候補（3案）

- `id` / `label`：A そのまま、B バランス、C 押し手ゼロ（押し手0にできないときは「押し手最少」）
- `tuning`：13本それぞれの音（midi）
- `base`：基音（一の音）
- `changes`：平調子から変えた弦と、何半音動かしたか
- `changedStrings`：変えた弦の本数
- `oshiCount`：押し手の回数
- `assignments`：音のリストと同じ順番で、各音の弦番号と押し手（0なし／1弱／2強）。休符は空

### ④ → フロント

JSONの形と縦譜の描き方は [frontend/README.md](frontend/README.md) にまとめています（フロントとの約束はこちらが正）。

### 確認画面のJSON（mainの設計案・未実装）

以下はmainで追加された、タイを分けたまま扱う別形式の設計案です。**`/api/convert` と `/api/analyze-notes` は未実装で、現行の `/api/review/*` とはURLも送受信形式も異なります。** この案へ統合する場合は、フロント・バック双方で形式変換とAPI実装を揃える必要があります。現在の接続には上の「PDF・PNGの読み取りと確認・編集（試作）」の仕様を使ってください。

設計上は `/api/convert` が返し、`/api/analyze-notes` に送るJSONを想定しています。楽譜に書いてある通りの形にしてある（編集しやすいように）。
[frontend/README.md](frontend/README.md) にも同じものを載せている。変えるときは両方直す。

```json
{
  "title": "糸",
  "composer": "中島みゆき",
  "tempo": 80,
  "time": { "beats": 4, "beatType": 4 },
  "keySharps": -2,
  "suspiciousMeasures": [1],
  "measures": [
    {
      "notes": [
        { "pitch": { "step": "D", "alter": 0, "octave": 5 }, "dur": "q", "dots": 0 },
        { "pitch": { "step": "D", "alter": 0, "octave": 5 }, "dur": "8", "dots": 1 },
        { "pitch": { "step": "D", "alter": 0, "octave": 5 }, "dur": "16", "dots": 0 },
        { "pitch": { "step": "D", "alter": 0, "octave": 5 }, "dur": "8", "dots": 0 },
        { "pitch": { "step": "C", "alter": 0, "octave": 5 }, "dur": "8", "dots": 0 },
        { "pitch": { "step": "B", "alter": -1, "octave": 4 }, "dur": "8", "dots": 0 },
        { "pitch": { "step": "G", "alter": 0, "octave": 4 }, "dur": "8", "dots": 0 }
      ]
    },
    {
      "notes": [
        { "pitch": { "step": "F", "alter": 0, "octave": 4 }, "dur": "8", "dots": 0 },
        { "pitch": { "step": "D", "alter": 0, "octave": 5 }, "dur": "16", "dots": 0 },
        { "pitch": { "step": "D", "alter": 0, "octave": 5 }, "dur": "16", "dots": 0, "tie": true },
        { "pitch": { "step": "D", "alter": 0, "octave": 5 }, "dur": "q", "dots": 0 },
        { "rest": true, "dur": "8", "dots": 0 },
        { "pitch": { "step": "B", "alter": -1, "octave": 4 }, "dur": "8", "dots": 0 },
        { "pitch": { "step": "D", "alter": 0, "octave": 5 }, "dur": "8", "dots": 0 },
        { "pitch": { "step": "F", "alter": 0, "octave": 5 }, "dur": "8", "dots": 0 }
      ]
    }
  ]
}
```

#### 曲全体

| 項目 | 意味 |
|---|---|
| `title` / `composer` / `tempo` / `time` | 曲名、作曲者、テンポ（♩=いくつ）、拍子。`/api/analyze` と同じ |
| `keySharps` | 調号の#の数（♭はマイナス。♭2つなら `-2`）。五線譜の調号を描くのと、↑↓キーで音を動かすのに使う |
| `suspiciousMeasures` | 楽譜認識が怪しい小節の番号（**0始まり**。`measures` の何番目か）。赤枠を出す。`/api/analyze-notes` に送るときは付けなくていい |
| `measures` | 小節のリスト。各小節の `notes` に、音符・休符を左から順に並べる |

#### 音符・休符1つ

| 項目 | 意味 |
|---|---|
| `pitch` | 音の高さ。休符には付けない |
| `pitch.step` | 音名（`C` `D` `E` `F` `G` `A` `B`） |
| `pitch.alter` | 実際に鳴る音の変化（`-1`＝♭、`0`、`1`＝#）。**調号で付く♭・#も含める**（♭2つの曲の B は `-1`）。MusicXML の `<alter>` と同じ |
| `pitch.octave` | オクターブ（真ん中のド＝`C4`）。MusicXML と同じ |
| `rest` | 休符なら `true`。音符なら書かない |
| `dur` | 音符の種類：`"w"` 全音符、`"h"` 2分、`"q"` 4分、`"8"` 8分、`"16"` 16分、`"32"` 32分 |
| `dots` | 付点の数（`0` か `1`） |
| `tie` | 次の音とタイでつながっているなら `true`（小節をまたいでもいい）。**まとめずに分けたまま**。まとめるのは `/api/analyze-notes` の中 |
| `tuplet` | 連符のまとまりの番号（曲の中で1から）。同じまとまりの音には同じ番号。連符でなければ書かない |
| `tupletN` | 何連符か（3連符なら `3`）。`tuplet` があるときだけ |

#### 決めごと
- 長さ・拍の位置はJSONに持たない（`dur`・`dots`・連符から計算できる）。小節の中の位置は、前の音から足していけば出る
- 1パート・単旋律だけ（今の解析と同じ）：パートが複数なら1つ目、和音は一番上の音、声部が複数なら1つ目。装飾音は入れない
- 拍が合わない小節もそのまま返す（直すのは確認画面でユーザーがやる）
- 曲の最後に続く休符だけの小節は、`/api/convert` で取り除いて返す
- 1小節目は弱起で短くてもいい
- 途中で拍子・調号が変わる曲は、今は考えない（最初のものを使う）

## ③ アルゴリズム

解き方はアルゴリズム担当にお任せ。箏のルールで分からないことは解析担当に聞く。

**弦の割り当て（assign.py）**
- 各音を、その音の弦をそのまま弾くか、半音下の弦を弱押し／全音下の弦を強押しして出す
- 押し手が少なく、手の移動（弦番号の差）が少ない弾き方が良い
- どの弦でも出せない音がある調弦は、良くない

**調弦の探索（tuning.py）**
- ルール
  - 各弦は、平調子の位置から上下1オクターブまで
  - 二〜巾は、隣の弦より低くしない（同じ高さはOK）
  - 一は例外：五と同じ音か、五の1オクターブ下
- 出してほしい3案
  - A そのまま：平調子のまま（基音だけ曲に合わせる）。その範囲で押し手が一番少ない基音
    - 平調子のままでは出せない音がある曲は、A を出さない（エラーにしない）
  - B バランス：押し手と調弦替えのバランスが良い案
  - C 押し手ゼロ：押し手が0の案
    - 押し手0にできない曲（使う音が13種類を超えるなど）は、押し手が一番少ない案を出し、`label` を「押し手最少」にする
- 調弦が同じ案は1つにまとめる（A → B → C の順で先のものを残す。例：B と C が同じなら A と B だけ）。まとめるのは to_json.py
- なので、フロントに渡る案は1〜3件
- 押し手も調弦替え（平調子から変える弦の本数）も、少ないほど良い

## ④ 整形のルール

- 1マス＝1拍。1拍の中の音はリストの順に縦に並べる（grid.py）
- 伸ばしと休みは区別しない（grid.py）
  - 音が1つも始まらない拍は ⊙（長い音の2拍目以降、1拍以上の休符）
  - 1拍より短い伸ばし・休みは △。拍をまたいで伸ばした音は、次の拍の先頭に △ を書く（例：付点4分＋8分 → `七 | △八`）
  - 同じマスで △ が続くときは1つにまとめる
- 直前の音と同じ弦・同じ押し手なら「、」にする。休符をはさんだら「、」にしない。⊙ は「、」にせず ⊙⊙ と書く（grid.py）
- 弦番号を漢字（七など）に、押し手を「ヲ」「オ」に変換する（to_json.py）

## 作る順番（当初の計画）

0. 環境（初期構築済み）：Dockerで起動すると `/docs` が開く。`main.py`にAPIの土台とCORS設定を用意済み。解析担当がAPI本体を拡張する
1. 型：`schemas.py` を作ってバックエンドの2人で確認
2. 並行して進める
   - 解析担当：`parse.py`。さくらさくらで音のリストが出る
   - アルゴリズム担当：`assign.py`。平調子に固定し、手で作った音のリストで動かす
3. つなぐ：parse → assign（平調子固定）→ grid → to_json → API。1案だけでもフロントにJSONが返る → フロントとつないでみる
4. `tuning.py`：3案が出る（アルゴリズム担当）
5. デモ曲で確認、改良

**当日までの目標**
- 最低限：3まで（デモ曲を入れるとJSONが返る）
- 理想：4の試作まで。フロントと一度つながっている
- 1日目15時の中間発表で「アップロード → 縦譜」を見せたい

### PDF・画像の読み込み（当初の拡張計画）

以下はmain側の設計案です。Audiveris・Java・OCRデータのDocker組み込みは今回実施しました。現行APIは `/api/review/*` で、下記の別形式のAPI案への統合は別途検討します。

1. 解析担当：MusicXML → 確認画面のJSON を先に作る（Audiverisがなくても `ito.musicxml` で作れる）。フロントはこれをダミーデータにして画面を作り始める
2. 並行して進める
   - アルゴリズム担当：DockerのイメージにAudiveris・Java・OCRデータを入れる（組み込み済み。サイズは `docker image ls` で確認）
   - 解析担当：`/api/convert`（PDF・画像 → Audiveris → 確認画面のJSON ＋ 怪しい小節）と `/api/analyze-notes`
   - フロント担当：確認画面（原本の表示 → 五線譜の表示 → 編集）
3. つなぐ：PDF をアップロード → 確認 → 糸譜 が一通り動く

## ルール

- 自分の担当ファイル以外は触らない
- `constants.py`、`schemas.py`、`requirements.txt` を変えるときは、Discordで一言伝えてから
- 作業前に `git pull`、区切りがついたら `commit` → `push`
- J-POPのデモ曲は `backend/private/` に置く（GitHubには上がらない）
- APIキーなどは `.env` に書く（GitHubには上がらない）

## まだ決まっていないこと

- 採点の重み：強押しと弱押しの差、調弦替え1本と押し手1回のどちらを重く見るか、手の移動の重み
- Docker環境での撮影条件・ページ数ごとの認識時間と精度の確認
- 確認・編集の試作を通常の変換画面へ統合する範囲
- 写真の受け付け範囲と、撮影条件ごとの認識精度
- Audiverisのライセンス（AGPL）の公開・配布時の扱いをチームで確認する

## 確認・編集機能の検証

```bash
docker compose exec backend python -m unittest discover -s tests -v
docker compose exec frontend npm test
docker compose exec frontend npm run build
```

大譜表の上下段・別パート・時間移動・上段休符・和音とタイ、上段の画像警告を合成譜面で検証しています。
曲情報補完・テンポ音符除外・通常の単旋律の回帰テストも含みます。実際の確認画面では警告表示・編集・確認済み操作・糸譜変換を確認します。

2026-11-29の検証：バックエンド46件・フロント12件が成功。上下2段の合成PDF/PNGは上段4音だけを返し、画像照合も4音を確認しました。実画面で音高警告の赤枠・理由・音符編集・確認済みと取消・糸譜変換を確認しています。

### 上段の照合範囲と「不一致候補」「未検証」の区別

原本の上下2段と再現した1段の画像全体を比較する処理ではありません。
原本画像の五線を検出し、先頭パートの上段だけを選んで、その音符と選択後のMusicXMLを比較します。
上段の探索範囲は隣の五線との中間で区切り、下段の高い音が上段へ混入しないようにします。
和音は画像側も同じ横位置の音符の最高音を選びます。XMLの音高に合う候補を選ぶことはせず、実際の音高差を隠しません。
上段に複数声部があり、画像から選択した声部だけを区別できない小節は `voice_check_unavailable` として比較を保留します。
`selection.excludedVoiceMeasures`（0始まり）が、その小節番号です。

- 赤枠：音高差・欠落タイ等の不一致候補、または拍数の不整合。原本で確認する対象で、正解保証ではありません。
- 黄枠：音符数・声部・段の対応付けができない未検証。**誤りと判定したものではありません。**
- `reviewIssues[].severity` の `warning` は不一致候補、`info` は未検証。従来どおり全件を返し、確認不能な箇所を隠しません。

確認画面は古いJSONの `image_note_count_mismatch` 等も未検証として扱います。
旧データの読み取り時メッセージは当時の文章なので、新しい文言で確認する場合は原本を再認識してください。

2026-11-29の照合範囲修正：バックエンド52件・フロント15件で、近接する下段音の除外・画像側の和音最高音選択・除外声部の未検証化・赤黄の表示区分を検証しました。
