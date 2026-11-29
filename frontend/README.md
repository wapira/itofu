# フロント設計書

調弦の候補1〜3案と、箏の楽譜（糸譜）を表示する画面です。PDF・PNGの確認・編集用バックエンドは実装済みで、確認画面の試作と通常画面への統合案もここに含みます。プロジェクト全体の概要は [リポジトリのREADME](../README.md) を見てください。

**フロントの役割**：通常画面ではAPIから返ってきた糸譜JSONを、並んでいる通りに描きます。楽譜の認識・解析や調弦の計算はバックエンドで行います。確認・編集画面では、返ってきた音データの編集と五線譜表示用MusicXMLの生成もフロントで担当します。

## PDF・PNGの確認・編集機能：フロント担当への共有

APIの仕様は [リポジトリREADMEの「PDF・PNGの読み取りと確認・編集（試作）」](../README.md#pdfpngの読み取りと確認編集試作) にまとめています。URL・送受信JSON・Score / Note・エラー・起動条件はそちらを共通の約束とします。

- 確認画面：`review.html`（ViteのURLの`/review.html`）。通常画面にもリンクがあります。大譜表は上段だけを表示・変換します。`selection` に原本の段数・選択した段と声部が入ります。
- 接続設定：`frontend/.env` の `VITE_API_BASE=http://127.0.0.1:8000`。Dockerの標準接続先は8000番です。8001番など別ポートを使う場合は末尾を合わせます。変更後はViteを再起動します。
- `127.0.0.1` はフロントを使う人自身のPCです。別PCのAPIを使う場合は、そのPCのIPを接続先にし、バックエンド側のCORSにブラウザで開くフロントのURLを追加します。
- 読み取り：`POST /api/review/recognize` にPDF・PNGをFormDataの `file` で送信。返る `score` を編集対象とし、`musicxml` から調号・音部記号なども取得します。`missing_fields` と `warnings` を扱い、仮のテンポを確定した認識結果として扱わないでください。
- 曲情報の補完：読み取りAPIがタイトル・作曲者・テンポを自動補完し、従来の `score` と `musicxml` に反映します。未抽出は `missing_fields`、抽出元・注意事項は `metadata.fields` / `metadata.warnings`、テンポ音符を演奏音から除外した履歴は `metadata.corrections` です。詳細は [自動補完の仕様](../README.md#タイトル作曲者テンポの自動補完) を参照してください。
- 原本画像の検査：同梱画面ではAPIの `suspiciousMeasures`（0始まり）と拍数チェックと組み合わせ、不一致候補は赤枠、対応付け不能は黄枠の未検証として表示します。「次の要確認へ」で理由を確認し、原本と照合後に小節を確認済みにできます。別の画面でも赤枠条件へ反映してください。理由は `reviewIssues`、検査範囲は `verification` で返ります。`noteIndex` はタイをまとめる前のMusicXMLの順番です。詳しい形式は [画像照合APIの説明](../README.md#原本画像との照合タイ音高) を参照してください。
- 編集中：ScoreからMusicXMLを生成し直して五線譜を更新します。原本PDF・PNGはそのまま保持します。編集のたびにAPIを呼ぶ必要はありません。
- 確定：人間の確認後、`POST /api/review/convert` に `{ "score": 編集後のScore, "confirmed": true }` をJSONで送信します。`_id` など表示用の情報や認識直後のMusicXMLは送りません。
- 変換結果：下の「JSONの形」と同じデータが返ります。候補数は1〜3件。Aがない場合もあります。
- エラー：HTTPステータスを確認し、JSONの `detail` を表示します。リクエスト検証エラーでは `detail` が配列になります。
- 認識はバックエンドのAudiverisで行います。フロントだけで表示・編集を試す場合は、試作画面で認識済みJSONを開けます。

今回のブランチには `review.html`・`review-*`・`review.js` と依存関係を含めます。通常画面のリンクから確認・編集機能を使えます。

**試作のファイル**

- `src/review.js`：画面操作・API通信。フロント側の接続処理の見本。
- `src/review-model.js`：編集用データ・拍数チェック・タイの結合／分割。
- `src/review-notation.js`：編集後のScore → MusicXML。
- `src/review-staff.js`：五線譜描画・音符のホバー／クリックによる編集開始。
- `src/review-source.js`：原本PDFの描画・ページ移動。
- `review.html` / `src/review.css`：画面構造・見た目。

試作は単旋律・一定拍子を対象としています。連符など一部の長さや歌詞・強弱記号は再現対象外です。画面が狭い場合は縦並びになります。

Dockerならリポジトリ直下で `docker compose up --build` すると、フロントとバックエンドが起動します（標準：画面5173番、API8000番）。ホストにNode.jsやAudiverisを入れる必要はありません。フロントの変更は `docker compose up -d --build frontend` で反映します。接続先は直下のCompose用 `.env` の `VITE_API_BASE` で指定できます。

Dockerを使わない場合の起動は `frontend/` で `npm ci` → `npm run dev`。通常画面の `src/api.js` はmainで実API接続に更新済みです。`src/review.js` も実APIを呼びます。

## スケジュール

- 11/25〜27：擦り合わせ
- 11/27：画面FIX
- 11/28（ハッカソン1日目）：APIとのつなぎ込み。「アップロード → 縦譜」ができるように

バックエンドができるまでは `sample.json`（ダミーデータ）で作ってください。

## たたき台（tatefu_app）

このフォルダのたたき台をベースに進めてください。

**そのまま使いたいところ**
- 読み込み→ 3案の比較→ 縦譜の表示・印刷　の流れ
- ドラッグ＆ドロップのアップロード、3枚のカード、調弦の切り替え、印刷ボタン、右端の縦書きタイトル、右から左に流れる列

**変えてほしいところ**
1. **楽器を三味線から箏に**：糸3本・本調子などの三味線の調弦・勘所の数字 → 箏の13本の弦（一〜巾）の漢字表記
2. **計算はフロントでしない**：`app.js` の parseMusicXML、generateTuningCandidates、mapMidiToString は削除し、JSONを読んで表示する形に
3. **練習曲のボタン**：内蔵の3曲 → `sample.json` を読む「お試し」ボタン1つに
4. **文言**：「ブラウザ完結・外部通信なし」は削除
5. **糸譜に統一**：箏の楽譜について「縦譜」ではなく「糸譜」という言葉を使うようにする。今回のテーマの「ito」とずれないようにするため

## 画面（通常画面への統合案）

この節はmainで追加された4画面への統合案です。以下の `/api/convert`・`/api/analyze-notes`、JPEG入力、VexFlowによる確認画面は未実装です。現在接続できるAPIは上記の `/api/review/recognize`・`/api/review/convert`（PDF・PNG入力）で、送受信形式もこの案とは異なります。

```
① アップロード → ② 確認（PDF・画像のときだけ。これから作る）→ ③ 調弦の候補 → ④ 糸譜
```

MusicXML を入れたときは②を飛ばして③へ進む。今の3画面に②を足すので、上の段階ナビと章の名前（今は序・破・急）を4つにする。

**アップロード**
- MusicXML（`.musicxml` / `.xml`）を選ぶと `/api/analyze` に送る
- PDF・画像（`.pdf` / `.png` / `.jpg`）を選ぶと `/api/convert` に送り、確認画面へ（これから作る）
- 送信中は「解析中」などを表示。エラーのときはメッセージを表示
- PDF・画像の読み取りは数十秒かかるので、「楽譜を読み取り中…」と、やめるボタン（`AbortController`）を出す

**確認（これから作る）**
- 左に原本（アップロードした PDF・画像）、右に読み取った五線譜を並べる
- 拍が合わない小節（`suspiciousMeasures` と、編集するたびにフロントで確かめ直した結果）を赤枠で示す
- 間違いがあれば、その場で直せる（下の「確認画面の作り方」）
- 「これで糸譜を作る」で `/api/analyze-notes` に送り、③へ。赤い小節が残っていたら「このまま進みますか？」と確かめる（弱起などで短いだけのこともあるので、進めなくはしない）

**調弦の候補3案**
- カードに表示：`label`、`description`、`tuning`（13本の音名）、`changedStrings`（変える弦の本数）、`oshiCount`（押し手の回数）
- 最初は B（バランス）を選んだ状態にする。B がないときは1件目を選ぶ
- 案は1〜3件（同じ調弦の案はバックエンドで1つにまとめるため）。件数を3と決めつけない

**縦譜**
- 選ばれた案の `measures` を、下の「縦譜の描き方」の通りに描く
- 調弦を切り替えると縦譜も切り替わる（APIは呼び直さず、受け取ったJSONの中で切り替える）
- 印刷ボタン（縦譜だけを印刷）

**画面サイズ**：PC前提。余裕があれば、スマホでカードが縦に並ぶ・縦譜が横スクロールで見られる程度に対応

## API

- `POST http://localhost:8000/api/analyze`：MusicXMLを `multipart/form-data` で送る（フィールド名は `file`）。下のJSONが返る
- `POST http://localhost:8000/api/review/recognize`：PDF・PNGをFormDataの `file` で送信。Score・MusicXML・未認識項目・注意事項が返る
- `POST http://localhost:8000/api/review/convert`：編集後のScoreと `confirmed: true` をJSONで送信。下の糸譜JSONが返る
- エラーの `detail` は文字列、リクエスト検証エラーでは配列
- `GET http://localhost:8000/api/health`：動作確認用
- http://localhost:8000/docs でAPIを試せる

フロントを開くアドレスとポート（例：Live Serverなら `http://127.0.0.1:5500`）が決まったら教えてください。バックエンドでCORSの許可に追加します。

## JSONの形

```json
{
  "title": "さくらさくら",
  "composer": "日本古謡",
  "tempo": 80,
  "time": { "beats": 4, "beatType": 4 },
  "candidates": [
    {
      "id": "B",
      "label": "バランス",
      "description": "平調子（一＝E）より六を全音上げる",
      "changedStrings": 1,
      "oshiCount": 1,
      "tuning": ["E","A","B","C","E","G","A","B","C","E","F","A","B"],
      "measures": [
        [ [ {"string":"七"} ], [ {"string":"七","repeat":true} ], [ {"string":"八"} ], [ {"rest":true} ] ],
        [ [ {"string":"七"} ], [ {"string":"八"}, {"string":"七"} ], [ {"string":"九","oshi":"ヲ"} ], [ {"rest":true} ] ]
      ]
    }
  ]
}
```

| 項目 | 意味 |
|---|---|
| `title` / `composer` / `tempo` / `time` | 曲名、作曲者、テンポ（♩=いくつ）、拍子 |
| `candidates` | 調弦の候補（A そのまま／B バランス／C 押し手ゼロ）。1〜3件。同じ調弦の案はまとめて先の1つだけ（例：B と C が同じなら A と B だけ）。平調子で弾けない曲は A がない。C は押し手0にできない曲では `label` が「押し手最少」になる（`oshiCount` が1以上）ので、ラベルは固定せず `label` をそのまま表示する |
| `description` | 調弦の説明文。変える弦が4本以上なら「平調子（一＝D）より5本の弦を変える」のように本数だけ書く |
| `changedStrings` | 平調子から変える弦の本数 |
| `oshiCount` | 押し手の回数 |
| `tuning` | 一〜巾の13本それぞれの音名。調号が♭系の曲は `B♭` `E♭` のように♭で、それ以外は `C#` のように#で書く |
| `measures` | 小節のリスト → 拍のリスト → 音のリスト の3段 |

| JSON | 楽譜に書くもの |
|---|---|
| `{"string":"七"}` | 七 |
| `{"string":"九","oshi":"ヲ"}` | ヲ九（弱押し） |
| `{"string":"九","oshi":"オ"}` | オ九（強押し） |
| `{"string":"七","repeat":true}` | 、（前の音の繰り返し） |
| `{"rest":true}` | ⊙（1拍ぶんの休符・伸ばし。続くときは ⊙⊙ と1マスずつ書く） |
| `{"rest":true,"short":true}` | △（1拍より短い休符・伸ばし。マスの中で音と一緒に並ぶ。例：`[{"rest":true,"short":true},{"string":"八"}]` → △八） |

## 確認画面のJSONの形（mainの設計案・未実装）

以下はmainで追加された、タイを分けたまま扱う別形式の設計案です。**`/api/convert` と `/api/analyze-notes` は未実装です。現行の `/api/review/*` へこの形式をそのまま送ることはできません。** 現在の接続には上の「PDF・PNGの確認・編集機能：フロント担当への共有」とリポジトリREADMEのScore形式を使ってください。この案への統合は、フロント・バック間で形式変換とAPI実装を揃えてから行います。

設計上は `/api/convert` が返し、`/api/analyze-notes` に送るJSONを想定しています。楽譜に書いてある通りの形にしてある（編集しやすいように）。
メインの [README](../README.md) にも同じものを載せている。変えるときは両方直す。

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

**曲全体**

| 項目 | 意味 |
|---|---|
| `title` / `composer` / `tempo` / `time` | 曲名、作曲者、テンポ（♩=いくつ）、拍子。`/api/analyze` と同じ |
| `keySharps` | 調号の#の数（♭はマイナス。♭2つなら `-2`）。五線譜の調号を描くのと、↑↓キーで音を動かすのに使う |
| `suspiciousMeasures` | 楽譜認識が怪しい小節の番号（**0始まり**。`measures` の何番目か）。赤枠を出す。`/api/analyze-notes` に送るときは付けなくていい |
| `measures` | 小節のリスト。各小節の `notes` に、音符・休符を左から順に並べる |

**音符・休符1つ**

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

**決めごと**
- 長さ・拍の位置はJSONに持たない（`dur`・`dots`・連符から計算できる）。小節の中の位置は、前の音から足していけば出る
- 1パート・単旋律だけ（今の解析と同じ）：パートが複数なら1つ目、和音は一番上の音、声部が複数なら1つ目。装飾音は入れない
- 拍が合わない小節もそのまま返す（直すのは確認画面でユーザーがやる）
- 曲の最後に続く休符だけの小節は、`/api/convert` で取り除いて返す
- 1小節目は弱起で短くてもいい
- 途中で拍子・調号が変わる曲は、今は考えない（最初のものを使う）

## 確認画面の作り方（mainの統合設計案）

以下の `src/confirm/`・VexFlow直接描画はmain側の設計案です。上に記載したローカルの `review-*`・OpenSheetMusicDisplayによる試作とは構成が異なります。ファイル構成や編集操作などの案は残し、統合時にフロント担当が選定してください。

**ファイルの分け方**

| ファイル | 役割 |
|---|---|
| `src/api.js` | `convertFile()`（PDF・画像 → 確認画面のJSON）と `analyzeNotes()`（確認画面のJSON → 調弦の候補）を足す |
| `src/confirm/original.js` | 原本の表示。PDFは PDF.js、画像は `<img>`。アップロードしたファイルをそのまま使う（バックエンドは使わない） |
| `src/confirm/model.js` | 編集用のデータと、編集の操作、小節の拍の確認、元に戻す。画面に触らない関数だけにする |
| `src/confirm/notation.js` | VexFlow で五線譜を描く。どの音符がデータの何番目かを覚えておく |
| `src/confirm/editor.js` | クリック・キー操作・ツールバーのボタンを、model.js の操作につなぐ |

足すライブラリ：`vexflow`、`pdfjs-dist`

**原本**
- PDF.js で全ページを canvas に描き、縦にスクロールして見られるようにする。拡大・縮小のボタンがあると見比べやすい
- Vite では worker の場所を指定する：`GlobalWorkerOptions.workerSrc = new URL('pdfjs-dist/build/pdf.worker.min.mjs', import.meta.url)`

**五線譜**
- 1段に4小節。連桁は `Beam.generateBeams`、タイは `StaveTie`、3連符は `Tuplet`、調号は `KeySignature`
- 拍が合わない小節も描けるように、`Voice` は `SOFT` モードにする（そうしないとエラーになる）
- 臨時記号を描くかどうかは `Accidental.applyAccidentals` で、調号と `alter` から決める
- 拍が合わない小節は、うしろに赤い四角を敷いて示す
- 編集するたびに全部描き直す

**編集**

ボタンを主にして、キーはおまけ（部活の学生は MuseScore のキー操作を知らない人が多いため）。

| 操作 | ボタン | キー |
|---|---|---|
| 音符を選ぶ | クリック | ← → |
| 高さ | ▲▼ | ↑ ↓（調号に合わせて1音ずつ） |
| ♯・♭・♮ | ボタン | — |
| 長さ | 16分・8分・4分・2分・全音符 | 数字キー |
| 付点 | ・ | . |
| 休符にする／音符に戻す | ボタン | 0 |
| 消す | 🗑 | Delete（消すと休符になる。小節の長さが崩れない） |
| 音を足す | ＋ | — |
| タイ | ⌒ | T |
| 元に戻す／やり直す | ↶ ↷ | Ctrl+Z / Ctrl+Y |

元に戻すは、編集の前にデータ全体をコピーして積んでおく。

**作る順番**
1. 解析担当に、`ito.musicxml` から確認画面のJSONを出してもらい、ダミーデータにする
2. 確認画面の枠と画面の流れ（4画面にする、PDF・画像を受け付ける、読み取り中の表示）
3. 原本の表示（PDF.js）
4. 五線譜の表示（VexFlow）＋赤枠＋「これで糸譜を作る」→ 一通りつながる
5. 編集：まず選ぶ・高さ・長さ・消す・元に戻す。そのあと休符・付点・タイ・足す・♯♭
6. 余裕があれば：原本の対応する場所を光らせる、直した MusicXML のダウンロード

## 縦譜の描き方

参考の楽譜の画像はDiscordで別に送っていますので見ていただきたいです。

- 箏の弦は13本。奥から 一 二 三 四 五 六 七 八 九 十 斗 為 巾
- **右の列から左へ**、各列は**上から下へ**読む
- 1マス＝1拍。太線が小節の区切り
- 弦ごとのレーンには分けず、1マスに弦名を書く
- 1拍に音が2つ以上あるときは、**1マスの中に縦に**並べる（1拍のリストの順に上から）
- 押し手は弦名の**左**に書く（ヲ＝半音上げる、オ＝全音上げる。例：「ヲ九」）
- ⊙＝1拍の休符・伸ばし、△＝1拍より短い休符・伸ばし、「、」＝前の音の繰り返し。指使いの数字は書かない
- 凡例も箏用に（⊙＝休符・伸ばし、△＝短い休符・伸ばし、、＝繰り返し、ヲ＝弱押し、オ＝強押し）
- **右端の縦書き部分**：タイトル、作曲者、テンポ、拍子、調弦（一〜巾と音名を縦に13行）、調弦の説明文
- 一列四小節

## 作業ルール

- 技術はお任せ（たたき台は素のHTML/CSS/JS）
- 作業は `frontend/` の中だけ。`backend/` は触らない
- 作業前に `git pull`、区切りがついたら `commit` → `push`
- Dockerで両方を起動できます。ホストでViteだけ動かす場合はDocker不要で、バックエンド担当が起動したAPIにも接続できます。

## 相談したいこと

- 箏の書き方で分からないことは、いつでもDiscordで聞いてください

警告の取扱いは `src/review-flags.js` に集約しています。フロントの回帰テストは `npm test`、本番ビルドは `npm run build` です。

画像警告は `reviewLevelFor()` で分類します。不一致候補は赤枠、音符数・複数声部などで対応付け不能なら黄枠の「未検証」です。`info` を「音が間違い」と表示しないでください。拍数のエラーは従来どおり赤枠です。
