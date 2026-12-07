# v1.8.1-jp.1

Based on [StarResonanceAutoMod v1.7.0](https://github.com/fudiyangjin/StarResonanceAutoMod/releases/tag/v1.7.0).

## 変更内容 / Changes

- `-g xdg` や `-g auto` でサーバー移動時の新規 TCP 接続を取りこぼし、モジュール分析が始まらない問題に対応。接続確認前のパケットを一時保留し、対象プロセスの接続と確認できたものだけを順番に解析します。
- サーバー検出に使ったペイロードを解析し、TCP セグメントの順序入れ替わり・部分的な重複を処理します。
- 保留は最大 3 秒・512 件・合計 2 MiB。期限や容量の超過、短時間で終了した接続、キャプチャ開始前の通信などは引き続き取りこぼす場合があります。対象外の通信へ自動で解析範囲を広げません。
- 日本向けクライアントで修正版の問題解消を確認いただきました。すべてのクライアント・通信環境での動作を保証するものではありません。

English: fixes missed data around new connections when using process filtering by temporarily buffering unverified packets until the connection is confirmed. The detection payload is parsed and TCP overlap / out-of-order handling is improved. Buffer limits and capture timing can still cause packet loss.

### v1.8.0-jp.2

- ゲームの配布元を `-g` / `--game` / `--game-capture-preference` で指定し、対応するプロセスの IPv4 TCP 接続を対象にできます。`legacy` または省略時は従来のプロセスによる絞り込みなしの動作です。
- ゲームプロセスの接続元 IPv4 アドレスからネットワークインターフェースを推定します。`-i` は推定より優先され、候補が一意に決まらない場合は手動選択します。
- プロセス選択、プライバシー、および接続情報の制限を各言語の README に追記しました。
- 注意: 接続情報の更新前に新しい TCP 接続のパケットが欠落する可能性があり、サーバー検出に使ったペイロードは解析されません。`-g` 指定時にデータを取得できない場合は `-g legacy` を試してください。

English: adds game process selection and startup interface inference from local IPv4 TCP connections. Explicit `-i` overrides inference; ambiguous cases require manual selection. Packets may be missed when connections change, and the detection payload is not parsed; use `-g legacy` as a workaround if necessary.

### v1.7.0-jp.1

- S4 のモジュールパケット解析に対応。`Item.ModPartLevel.Levels`（field 21）を属性 ID で読み込み、空または未設定の場合は旧形式の `InitLinkNums` を利用します。
- 通常アイテム混在時の解析打ち切りと、旧形式データ欠落時の例外を修正。値のない属性・モジュールをスキップします。
- 表示言語の既定値を英語に変更。`--lang ja` で日本語のヘルプ、操作案内、結果と Python ログを利用できます。中国語は `--lang zh` で利用できます。
- 日本語のモジュール名・パワーコア名は [スタレゾ Wiki（版 8447）](https://bpsr-wiki.regnas.blue/wiki/戦闘系育成要素/モジュール?oldid=8447) を参考に対応。数値 ID は既存の意味・効果から対応づけています。
- 精選系はユーザー確認に基づき「EXC攻撃型モジュール・精選」「EXC支援型モジュール・精選」「EXC防御型モジュール・精選」に修正。
- 日本語属性名入力は中点 `・` の省略を許容。極系では `極・` も省略でき、`極・HP吸収` / `極HP吸収` / `HP吸収` は同じ属性として扱います。`-attr` / `-exattr` / `-mas` すべてに適用されます。以前の日本語名も別名として利用できます。
- Windows の CPU / CUDA 版 exe をビルドするリリースワークフローを追加。日本語翻訳、ネイティブ拡張を同梱し、パッケージ化した exe でも三言語ヘルプと新形式データのオフライン計算を検証します。
- リポジトリを **StarResonanceAutoMod_JP** に改名。

English: supports S4 module values with legacy fallback; defaults to English;
adds Japanese CLI inputs, prompts, logs and results, Wiki-aligned terminology,
EXC preferred-module names, and optional middle dots / extreme-core prefixes.
Earlier Japanese input names remain accepted. Ships freshly built Windows CPU
and CUDA executables in the upstream-style folder layout.

## 配布構成 / Package layout

```text
StarResonanceAutoMod_JP_Release_v1.8.1-jp.1/
  StarResonanceAutoMod_Release_CPU/
    StarResonanceAutoMod.exe
    modules.vdata
    README.txt
    LICENSE
  StarResonanceAutoMod_Release_CUDA/
    StarResonanceAutoMod.exe
    modules.vdata
    README.txt
    LICENSE
  README*.md
  Update.txt
  LICENSE
```

Windows 10/11 x64。キャプチャには Npcap が必要です。CPU 版は AVX2 対応 CPU が必要です。
CUDA 版は CUDA 12.9 でビルドし、RTX 20/30/40/50 系のターゲットを含みます。
CUDA を利用できない場合は CPU にフォールバックします。このリリースでは OpenCL は含みません。
`modules.vdata` は上流に含まれるサンプルで、実際の自身のモジュールはキャプチャして取得してください。

新形式パケット対応の参照: [c7a1b736](https://github.com/fudiyangjin/resonance-logs-cn/commit/c7a1b73649c3fda73f10d3fdd946027f5d548050)。
参照リポジトリ HEAD `ed85bbb2eef66727bdfa330d8cf687dac8e6bc1a` でも同じ方式を確認しました。
すべての地域の実際のゲーム通信は未検証です。
C++ / GPU 内部の診断と OS メッセージは英語の場合があります。

Windows / Linux の回帰テストは CI で実行します。リリースジョブは CPU / CUDA
各ビルドの回帰テストおよび exe のスモークテストに成功した場合のみ公開します。

ソースコードはこのタグの GitHub 標準 Source code アーカイブで取得できます。
CCCL の固定サブモジュールはソースビルド時に `git submodule update --init --recursive` で取得してください。
ライセンスは上流同様 AGPL-3.0（同梱 LICENSE を参照）。
