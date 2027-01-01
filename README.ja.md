<img src="docs/pictures/banner.svg" alt="Verdandi: プルリクエストで依存関係が実際にどう変わるのかを確かめる" width="100%">

<p align="center">
<a href="README.md">English</a> &nbsp;·&nbsp;
<a href="README.ru.md">Русский</a> &nbsp;·&nbsp;
<a href="README.zh-CN.md">简体中文</a> &nbsp;·&nbsp;
<a href="README.pt-BR.md">Português (Brasil)</a> &nbsp;·&nbsp;
<a href="README.ja.md">日本語</a> &nbsp;·&nbsp;
<a href="README.es.md">Español</a>
</p>

<p align="center">
<a href="https://github.com/marketplace/actions/hammerhall-verdandi"><img src="https://img.shields.io/badge/marketplace-Hammerhall%20Verdandi-3D1C52?logo=githubactions&amp;logoColor=white" alt="GitHub Marketplace: Hammerhall Verdandi"></a>
<a href="https://github.com/Hammerhall/hammerhall-verdandi/releases"><img src="https://img.shields.io/github/v/release/Hammerhall/hammerhall-verdandi?color=3D1C52&amp;label=release" alt="最新リリース"></a>
<a href="https://github.com/Hammerhall/hammerhall-verdandi/actions/workflows/checks.yml"><img src="https://github.com/Hammerhall/hammerhall-verdandi/actions/workflows/checks.yml/badge.svg?branch=main" alt="main ブランチのチェック"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-3D1C52" alt="ライセンス: Apache 2.0"></a>
</p>

<p align="center">
<a href="#クイックスタート">クイックスタート</a> &nbsp;|&nbsp;
<a href="#教えてくれること">教えてくれること</a> &nbsp;|&nbsp;
<a href="#対応言語">対応言語</a> &nbsp;|&nbsp;
<a href="#ドキュメント">ドキュメント</a>
</p>

1 行変えただけで、何十ものライブラリが一緒に変わる。それでも diff に出るのは、その 1 行だけです。Verdandi は変更前と変更後の依存ツリー全体を比べて、本当は何が変わったのかを、プルリクエストに**1 件のコメント**で知らせます。

<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/pictures/comment-en-dark.png">
<img src="docs/pictures/comment-en-light.png" alt="ボットのコメント: 8 個中 7 個のライブラリが新しいバージョンになり、2 個が追加され、1 個がダウングレードされました。同じ内容のテキストは下に折りたたまれています。" width="100%">
</picture>

ボットのコメントは英語かロシア語で書かれます。画像は英語の例です。

<details>
<summary>同じコメントのテキスト版。プロジェクトとライブラリは架空ですが、文面はボットが実際に書くものなので英語です</summary>

> ### What actually changed
> **New version: 7 of 8 · added 2 · removed 0 · downgraded 1**
>
> Edit: 2 `pom.xml` files, +31 −2. Of the new versions: in the product — 6, tests only — 1.
>
> **Worth a look**
> - ⬇️ Version went **down**: `com.example.fonts:metrics` 7.5.0 → 7.3.0 — via `com.example.sheets:excel`
> - 🔀 Modules use **different versions**: `com.example.storage:files` — 1.4.0 in `checkout`; 1.6.0 in `warehouse`
> - ⚠️ First version number changed (in the product): `com.example.mail:client` 5.2.1 → 6.0.0
> - ➕ Added: `com.example.sheets:excel` 5.4, and 1 with it: `charts` 1.8
>
> **The rest of the product:** `com.example.platform` (4 libraries) 4.1.0 → 4.2.0

</details>

プルリクエストのチェックを赤くすることも、何かを書き換えることもありません。新しく push すると、同じコメントが更新されます。ライブラリが変わっていなければ、ボットは黙っています。

## 教えてくれること

| 記号 | わかること |
|---|---|
| ⬇️ **ダウングレード** | バージョンが下がったことと、どのライブラリが引き下げたのか |
| 🔀 **バージョンの食い違い** | 1 つのライブラリが、モジュールによって 2 つのバージョンになっている |
| 🧩 **ファミリー内の不揃い** | Jackson の半分が 2.21、もう半分が 2.18 という、作者もテストしていない組み合わせ |
| ⚠️ **大きなジャンプ** | バージョンの最初の数字が変わった: 5.2.1 → 6.0.0 |
| 🚨 **同じバージョン、違う中身** | バージョンはそのままなのに、チェックサム、コミット、取得元のどれかが変わった（npm、Python、GitHub Actions） |
| ⚙️ **インストール時のコード実行** | パッケージがインストール時に自分のコードを実行するようになった（npm、Python） |
| ➕ **増えたものと消えたもの** | 何が入り、何を連れてきて、何がなくなったのか |
| 📦 **どこに入るか** | 製品に入るのか、テストと開発だけで使うのか |

## クイックスタート

次の内容を `.github/workflows/verdandi.yml` として保存します。

```yaml
name: Verdandi

on:
  pull_request:
    paths: # leave the ones you have
      - '**/pom.xml'
      - '.mvn/**'
      - '**/package-lock.json'
      - '**/uv.lock'
      - '**/poetry.lock'
      - '**/*requirements*.txt'
      - '.github/workflows/**'

concurrency:
  group: verdandi-${{ github.event.pull_request.number }}
  cancel-in-progress: true

permissions: {}

jobs:
  lists: # runs Maven on the code of the pull request, so it may only read
    runs-on: ubuntu-24.04
    timeout-minutes: 15
    permissions:
      contents: read
    steps:
      - uses: actions/checkout@3d3c42e5aac5ba805825da76410c181273ba90b1 # v7.0.1
        with:
          fetch-depth: 2
          persist-credentials: false
      - uses: Hammerhall/hammerhall-verdandi@488e32815893e1731065cb357180da0a4db37d8d # v0.3.0
        with:
          mode: collect
          language: en # or ru

  comment: # writes to the pull request, so the code of the project never gets here
    needs: lists
    runs-on: ubuntu-24.04
    timeout-minutes: 5
    permissions:
      pull-requests: write # one comment; this job has no code and no secrets
    steps:
      - uses: Hammerhall/hammerhall-verdandi@488e32815893e1731065cb357180da0a4db37d8d # v0.3.0
        with:
          mode: comment
          language: en # or ru
```

これだけです。シークレットも、アカウントも、サーバーもいりません。次に依存関係を変更するプルリクエストから、コメントが付きます。

ボットを外すときは、このファイルを削除してください。

## 対応言語

| 言語 | 状況 |
|---|---|
| **Maven** | 対応済み |
| **npm**: TypeScript と JavaScript | 対応済み、[詳しくは専用ページへ](docs/npm.md) |
| **Python**: uv、Poetry、Pipenv、pip | 対応済み、[詳しくは専用ページへ](docs/python.md) |
| **GitHub Actions**: ワークフローの `uses:` | 対応済み、[詳しくは専用ページへ](docs/github-actions.md) |
| スクリプト | 予定 |

さらに Verdandi は、更新用のプルリクエストを自分で作ることも学んでいるところです。一緒に更新すべきものは、同じグループにまとめます。

## 安心して導入できる理由

- **ジョブは 2 つ**: 片方はビルドを実行し、読み取りしかできません。もう片方はコメントを書き、あなたのコードを見ることはありません。[分けている理由](docs/two-jobs.md)
- **フォークでも動く**: `pull_request_target` は使いません。書き込み権限がなければ、結果はワークフロー実行の概要に残ります。
- **インストールするものはなし**: 使うのは Python と標準ライブラリだけです。導入する前に全部読めます。Maven なら `verdandi.py` の 1 ファイルだけ、ほかの言語ではそこに `comparison.py` と `ecosystems` フォルダーが加わります。
- **SHA で固定**: ボットは完全なコミット SHA で呼び出します。ボットが使う 2 つのアクションも同じです。

まだ若いボットですが、私たちはすでに頼りにしていて、確認も重ねています。実際のプロジェクトで、一覧は `mvn dependency:tree` と 1 行ずつ一致し、名前とバージョンは、npm では `npm query` と、uv では `uv export` と一致しています。リリースごとの変更点は[変更履歴](CHANGELOG.md)にあります。

## ドキュメント

以下のページは英語版とロシア語版のみです。

| ページ | 内容 |
|---|---|
| [設定](docs/settings.md) | すべての設定、1 つのリポジトリに複数のビルドがある場合、新しいリリースへの更新、手元での実行 |
| [npm](docs/npm.md) | `package-lock.json` の何を見るのか、1 つのジョブだけで導入する方法 |
| [Python](docs/python.md) | `uv.lock`、`poetry.lock`、`Pipfile.lock`、`pylock.toml`、`requirements.txt` についての同じ説明 |
| [GitHub Actions](docs/github-actions.md) | `uses:` のタグ、SHA、所有者と、GitHub に問い合わせなければわからないこと |
| [ジョブが 2 つある理由](docs/two-jobs.md) | 各ジョブにできること、ボットが信用しないもの |
| [ファミリー内の不揃い](docs/families.md) | ボットが知っている 20 のファミリーと、正常とみなすもの |
| [制限](docs/limits.md) | ボットに見えないもの、1 回の実行にかかるコスト |

## このように作った理由

ボットのもとになっている考え方は、[Hammerhall Ledger](https://hammerhall.io/en/ledger)（英語）で、自分でも再現できる実験とともに順を追って説明しています。

- [チェックに必要な権限はどれくらいか](https://hammerhall.io/en/ledger/assurance/4-token-rights): ジョブが 2 つあり、それぞれが別の権限を持つ理由。
- [GitHub Actions を完全な SHA に固定する](https://hammerhall.io/en/ledger/assurance/5-pinned-actions): ボットをタグではなく完全な SHA で呼び出す理由。
- [誰も読まなかったライセンス](https://hammerhall.io/en/ledger/assurance/9-dependency-license): 新しいライブラリが、ほかに何を持ち込むのか。追加されたことはボットが知らせますが、その条件を読むのはあなたです。

## 参加するには

Verdandi は Hammerhall で実際に使われていて、私たち自身のプルリクエストも読んでいます。開発者は 1 人で、落ち着いたペースで進めています。issue にはすべて目を通しますが、返事には時間がかかることがあります。アイデアやバグ報告は [issue](https://github.com/Hammerhall/hammerhall-verdandi/issues) へどうぞ。英語かロシア語でお願いします。コードを書く前にも、まず issue を立ててください（[ここでの進め方](CONTRIBUTING.md)）。

脆弱性を見つけた場合は、[非公開で報告](SECURITY.md)してください。

## 名前の由来

Verdandi（ヴェルダンディ）は、北欧神話で運命の糸を紡ぐ 3 人のノルンの 1 人です。Urd は「かつてあったこと」、Skuld は「これから起こること」、そして Verdandi は「今起きていること」。ボットが見ているのも同じく今、つまりこのプルリクエストが変えようとしていることです。

制作: [Hammerhall](https://hammerhall.io)。ライセンス: [Apache 2.0](LICENSE)。

このページは翻訳です。原文は[英語版の README](README.md) で、内容が異なる場合は英語版が優先されます。翻訳の誤りは [issue](https://github.com/Hammerhall/hammerhall-verdandi/issues) でお知らせください。
