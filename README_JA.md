# Star Resonance Auto Module Filter（日本語対応版）

[English](README.md) | [中文](README_ZH.md)

ブループロトコル：スターレゾナンスのモジュール情報をパケットから取得し、属性の条件に合う組み合わせを計算します。

## 主な機能

- パケットからモジュール情報を取得
- C++ による組み合わせ最適化（CPU / CUDA）
- カテゴリ、対象属性、属性値の合計による絞り込み
- 英語・日本語・中国語での表示と入力

## exe から実行する

1. [リリースページ](https://github.com/kama6012/StarResonanceAutoMod_JP/releases)から ZIP をダウンロードして展開します。
2. CPU 版または CUDA 版のフォルダーを開き、ターミナルから実行します。

```powershell
.\StarResonanceAutoMod.exe --lang ja -a
```

Windows 10/11 x64、AVX2 対応 CPU、キャプチャ用の Npcap が必要です。
CUDA 版は対応 NVIDIA GPU を利用し、利用できない場合は CPU に切り替わります。
変更履歴は[リリースノート](https://github.com/kama6012/StarResonanceAutoMod_JP/releases)を参照してください。

## ソースから実行する

Windows 10/11、Python 3.10 以上、Git、Visual Studio Build Tools（C++ デスクトップ開発と Windows SDK）が必要です。パケットの取得には Npcap も必要です。オフライン計算ではパケットを取得しません。

PowerShell で実行します。

```powershell
git clone https://github.com/kama6012/StarResonanceAutoMod_JP.git
cd StarResonanceAutoMod_JP
python -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
$env:FORCE_CPU = '1'
cd cpp_extension
python setup.py build_ext --inplace
cd ..
python star_railway_monitor.py --lang ja --help
```

CUDA / OpenCL ビルドは [英語の説明](README.md)を参照してください。exe を PyInstaller で作成する場合は `--add-data "locales/ja.json;locales"` を指定して翻訳ファイルを含めてください。C++ 拡張やキャプチャ関連ライブラリも必要です。

## 使用例

```powershell
# ネットワークインターフェースの一覧
python star_railway_monitor.py --lang ja --list

# 自動選択してキャプチャを開始し、ゲームに再ログインしてキャラクターを選択
python star_railway_monitor.py --lang ja -a

# グローバル版Steamのゲームプロセスの通信だけを対象にする
python star_railway_monitor.py --lang ja -a --game-capture-preference steam

# 独自の実行ファイル名を指定する
python star_railway_monitor.py --lang ja -a --game-capture-preference custom --game-capture-custom-exe MyGame.exe

# 攻撃モジュールから、指定した属性を持つものを選別
python star_railway_monitor.py --lang ja -a -c 攻撃 -attr 筋力強化 集中・会心

# 組み合わせ全体の集中・会心を 8 以上にする
python star_railway_monitor.py --lang ja -a -mas 集中・会心 8

# 回復系属性をスコア計算から除外（モジュール自体を除外する指定ではありません）
python star_railway_monitor.py --lang ja -a -exattr 特攻回復強化 マスタリー回復強化

# プログラムと同じフォルダーの modules.vdata を使って再計算
python star_railway_monitor.py --lang ja --load-vdata -cs 5
```

## プロセスの選択

`--game-capture-preference`（省略形: `--game`、`-g`）には、次の選択肢を指定できます。

| 選択肢 | 対応クライアント・動作 | 主な配信リージョン | 対象の実行ファイル名 |
|---|---|---|---|
| `legacy` | 省略時の既定動作。プロセスによる絞り込みを行わない | 指定なし | 指定なし |
| `auto` | 以下の既知のクライアントをすべて対象にする | 以下の各リージョン | 以下の既知の実行ファイル名すべて |
| `wegame` | WeGame 版 | 中国 | `Star.exe` |
| `standalone` | グローバル版 ランチャー | 北米・中南米・欧州・中東・オセアニア | `BPSR.exe` |
| `steam` | グローバル版 Steam | 北米・中南米・欧州・中東・オセアニア | `BPSR_STEAM.exe` |
| `epic` | グローバル版 Epic Games Store | 北米・中南米・欧州・中東・オセアニア | `BPSR_EPIC.exe` |
| `haoplaysea` | HaoPlay SEA ランチャー | 東南アジアの一部・インド | `StarSEA.exe` |
| `haoplayseasteam` | HaoPlay SEA Steam 版 | 東南アジアの一部・インド | `StarSEA_STEAM.exe` |
| `xdg` | X.D. Global ランチャー | 日本・韓国 | `StarASIA.exe` |
| `xdgsteam` | X.D. Global Steam | 日本・韓国 | `StarASIA_STEAM.exe` |
| `custom` | 独自の実行ファイル名を指定 | クライアントによる | `-g custom --game-capture-custom-exe yourbpsr.exe` |

ランチャー版とSteam版を同時起動する場合等に、このオプションを利用してください。
同名プロセスが複数ある場合はすべて対象です。`--load-vdata` 有効時には、この設定は影響しません。

`-g xdg` のように `legacy` 以外を指定すると、起動時に対象プロセスの IPv4 TCP 接続のローカルアドレスから稼働中のインターフェースを推定します。`-a` を併用してもゲームの接続を優先し、`-i` を指定した場合はその指定を優先します。ゲームを先に起動して接続してください。一致がない場合や複数ある場合は手動選択となります。インターフェースは起動時に一度選択され、VPN や接続変更には自動追従しません。必要なら `--list` と `-i` を使用してください。`legacy` または `-g` 省略時の `-a` は従来どおり既定経路を使用します。

### プライバシーと利用上の注意

自身が管理し、通信の取得を許可された環境でのみ使用してください。プロセス名と TCP 接続情報はローカルで照合し、この推定機能から外部送信しません。ただしパケットキャプチャは選択したインターフェース上の他の通信も取得し得るため、後段で対象プロセスに絞っても完全な分離は保証されません。既存のログにはインターフェース名・IP アドレス・接続先などが含まれ、`modules.vdata` にはゲームデータが保存されます。ログや保存データを共有する前に内容を確認し、必要に応じて削除・匿名化してください。実行ファイル名の一致だけでは真正なゲームを保証できず、共有端末では同名の他ユーザーのプロセスも対象になり得ます。利用者はゲームやネットワークの規約、関係者の同意を確認し、管理者権限は必要な場合に限って使用してください。

- プロセスの判定はインストール場所ではなく実行ファイル名で行い、大文字・小文字を区別しません。`custom` にはパスではなくファイル名を指定し、`.exe` は省略できます。`--game-capture-custom-exe` は `custom` と組み合わせてください。
- `legacy` 以外では対象プロセスの IPv4 TCP 接続を定期的に取得し、未確認の接続を検出すると早期に再確認します。未確認のペイロードは最大 3 秒、512 件、合計 2 MiB までメモリ内に保留し、対象プロセスの接続と確認できたものだけを解析します。期限切れや上限超過、短時間で閉じた接続、キャプチャ開始前の通信は取りこぼす場合があります。無制限の解析には切り替わりません。
- 接続を検出できない場合は、対象ゲームの起動、配布元の指定、ゲームが使うネットワークインターフェース、およびプロセスの参照権限を確認してください。必要に応じて管理者権限で実行してください。

## モジュールの扱い

キャプチャした情報は `modules.vdata` に保存されます。リポジトリに最初から含まれるファイルは上流のサンプルです。自身のモジュールを使うには、先にキャプチャしてください。

言語指定を省略すると英語になります。英語・日本語・中国語の入力は表示言語にかかわらず利用できます。空白を含む英語名は `-attr "Strength Boost" "Crit Focus"` のように引用符で囲みます。

属性名の入力では `・` を省略できます。極系は先頭の `極・` も省略でき、`極・HP吸収` / `極HP吸収` / `HP吸収` は同じ属性として扱います。`集中・会心` / `集中会心` も同じです。`-attr`、`-exattr`、`-mas` のすべてで有効です。

カテゴリは `攻撃` / `防御` / `支援` / `すべて`（英語: `attack` / `guardian` / `support` / `all`）です。

| ID | 日本語入力 | 英語入力 |
|---|---|---|
| 1110 | 筋力強化 | Strength Boost |
| 1111 | 敏捷強化 | Agility Boost |
| 1112 | 知力強化 | Intellect Boost |
| 1113 | 特攻ダメージ強化 | Special Attack |
| 1114 | 精鋭打撃 | Elite Strike |
| 1205 | 特攻回復強化 | Healing Boost |
| 1206 | マスタリー回復強化 | Healing Enhance |
| 1407 | 集中・詠唱 | Cast Focus |
| 1408 | 集中・攻撃速度 | Attack SPD |
| 1409 | 集中・会心 | Crit Focus |
| 1410 | 集中・幸運 | Luck Focus |
| 1307 | 魔法耐性 | Resistance |
| 1308 | 物理耐性 | Armor |
| 2104 | 極・ダメージ増強 | DMG Stack |
| 2105 | 極・適応力 | Agile |
| 2204 | 極・HP凝縮 | Life Condense |
| 2205 | 極・応急処置 | First Aid |
| 2404 | 極・HP変動 | Life Wave |
| 2405 | 極・HP吸収 | Life Steal |
| 2406 | 極・幸運会心 | Team Luck&Crit |
| 2304 | 極・絶境守護 | Final Protection |

## 検証

```powershell
python -m unittest discover -s tests -v
```

新形式のバイナリ、旧形式へのフォールバック、欠落値、混在する通常アイテム、同梱の旧データ、日本語入出力と翻訳のプレースホルダーを確認します。C++ 拡張が未ビルドの場合はネイティブ連携テストがスキップされます。CI は Windows / Linux で CPU 拡張をビルドしてからテストします。

Protobuf 定義の再生成手順は [protocol/README.md](protocol/README.md) にあります。
