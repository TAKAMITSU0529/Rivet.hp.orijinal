# CHECKLIST ── Rivet公式サイト＋ブログ 夜間自律稼働（2026-12-18）

- **対象リポジトリ**: `TAKAMITSU0529/Rivet.hp.orijinal`
- **作業ブランチ**: `night/rivet-site-blog-20261218`（専用 `worktree` にて本体フォルダ非干渉で作業）
- **土台コミット（`origin/main`）**: `2f3c9ab`
- **一時スクショ退避先（worktree外）**: `/tmp/night_rivet_20261218/`
- **比較画像・レポート保存先**: `docs/pr-nightly-20261218/`
- **準拠プロトコル**: 社内共通 `AI_Company/04_Protocols/夜間自律稼働の型_2026-12-17.md`

## 状態記号
- `[ ]` 未着手 / `[~]` 作業中 / `[x]` 合格・コミット済み / `[!]` 保留（同一失敗2回で巻戻しスキップ） / `[S]` 安全停止

---

### ITEM-01: 自動チェッカー整備（`tools/check_site.py`）とベースライン計測
- 状態: `[x]`
- 対象ファイル: `tools/check_site.py`, `docs/pr-nightly-20261218/CHECKLIST.md`
- 実測結果:
  - `qa_check.py` 差分判定：新規 FAIL 0件（既知ベースライン 12件＋`docs/pr-*` 14件＝計26件分離）
  - 既知バグ再現検出：`index.html @390px`・`media-001.html @390px` の `.menu-toggle` 0x0px、`contact.html @390px` の横はみ出し +10px（`div.orb.orb-2`, `div.big-text-bg`）
  - 変更前スクショを `/tmp/night_rivet_20261218/before/` へ保存完了

### ITEM-02: 既存UIバグ2件の修正と前後比較検証
- 状態: `[x]`
- 対象ファイル: `style.css`, `script.js`, `contact.html`（`data-demo` 属性・送信仕様は一切不変）
- 実測結果:
  - `index.html @390px`・`media-001.html @390px`：`.menu-toggle` 44×44px、クリックで5リンク表示（Service/Work/Media/About Us＋Contact CTA）、Escapeで閉鎖＆フォーカス復帰を確認
  - `contact.html @390px`：横はみ出し +10px → 0px 達成
  - `tools/check_site.py` 全5ページ×390/1280px 新規 FAIL 0件（PC 1280px 見た目不変）
  - 比較画像保存：`docs/pr-nightly-20261218/compare_item02_mobile_menu_390.png`、`compare_item02_contact_390.png`、`compare_item02_index_pc_1280.png`

### ITEM-03: Media 入稿ツール（`tools/media/build_media.py`）の残課題2点修正＋単体テスト新設
- 状態: `[x]`
- 対象ファイル: `tools/media/build_media.py`, `tools/media/test_build_media.py`（`media-template.html` 未変更）
- 実測結果:
  - `resolve_og_image()`＋`--site-url`（既定 `https://rivet-link.com`）追加、2階層入れ子リスト（`ul`/`ol` 混在対応）実装
  - `python3 -m unittest discover -s tools/media -p "test_*.py" -v`：**6/6 PASS**（表紙あり見本 `og:image` 絶対URL・`--site-url` 切替・入れ子リスト・単層空行互換・絵文字除去・`status: 下書き` 拒否・`--dry-run` 回帰なし）

### ITEM-04: ブログ第1号候補の非本番プレビュー生成と安全検査
- 状態: `[x]`
- 対象原稿（読み取り専用・無改変）: 社内 Obsidian 保管原稿 `2026-07-22_AI格差の正体は性能ではなく渡す前だった.md`
- 実測結果:
  - 全文193行スキャン：顧客実名 0件・社内パス 0件・絵文字 0件。L86「約500万円の見積で、失注したんです。」は朝レポートの社長確認項目へ明記。L100 の未差し替え画像メモ `[画像：「社長の頭の中」フォルダのスクリーンショット]` は原本無改変のまま生成HTML（`media-006.html`）から安全に除外し、朝レポートで画像挿入要否を確認項目化
  - `build_media.py --dry-run` → 本生成：`media-006.html` 生成＋`index.html` Media 先頭にカード追加（仮記事 `media-001〜005.html` 無削除）
  - `tools/check_site.py` 6ページ×390/1280px 新規 FAIL 0件（`media-006.html @390px` でもスマホメニュー 44×44px・開閉・Escape・フォーカス復帰を確認）
  - 比較画像保存：`compare_item04_media_top_1280.png`、`compare_item04_media_top_390.png`、`preview_item04_media006_pc_sp.png`

### ITEM-05: 独立検品（designer＋qa-inspector）＋朝確認用パッケージ＋Draft PR 作成
- 状態: `[x]`
- 対象ファイル: `docs/pr-nightly-20261218/MORNING_REPORT.md`, 比較画像6枚, Draft PR
- 実測結果:
  - designer（たくみ）：1回目指摘（PC 1280px ヘッダー中央配置ズレ・SPメタ行1文字改行）を修正・再撮影 → **2回目 OK（PR提出可）**
  - 検証官（`qa-inspector` あかり）：1回目指摘4件（中2・低2：公開リポ `/Users/` 除去・PCヘッダー中央維持・Media比較図見出し/下端・コメント/gitignore）を全解消 → **2回目 出荷可（高0・中0・低0）**
  - 履歴含め `/Users/` 露出 0件・`git diff --check` エラー 0件・Draft PR 作成完了（マージ・本番公開は未実施）
