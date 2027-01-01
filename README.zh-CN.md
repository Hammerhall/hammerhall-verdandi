<img src="docs/pictures/banner.svg" alt="Verdandi：看清一个 Pull Request 到底改动了哪些依赖" width="100%">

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
<a href="https://github.com/Hammerhall/hammerhall-verdandi/releases"><img src="https://img.shields.io/github/v/release/Hammerhall/hammerhall-verdandi?color=3D1C52&amp;label=release" alt="最新版本"></a>
<a href="https://github.com/Hammerhall/hammerhall-verdandi/actions/workflows/checks.yml"><img src="https://github.com/Hammerhall/hammerhall-verdandi/actions/workflows/checks.yml/badge.svg?branch=main" alt="main 分支的检查"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-3D1C52" alt="许可证：Apache 2.0"></a>
</p>

<p align="center">
<a href="#快速开始">快速开始</a> &nbsp;|&nbsp;
<a href="#它会提醒什么">它会提醒什么</a> &nbsp;|&nbsp;
<a href="#支持的语言">支持的语言</a> &nbsp;|&nbsp;
<a href="#文档">文档</a>
</p>

你只改了一行，跟着变的却是几十个库，而 diff 里只看得到那一行。Verdandi 会对比改动前后的整棵依赖树，然后在 Pull Request 里**用一条评论**说清楚到底变了什么：

<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/pictures/comment-en-dark.png">
<img src="docs/pictures/comment-en-light.png" alt="机器人的评论：8 个库中有 7 个换了版本，新增 2 个，降级 1 个。下方折叠部分是同样内容的文字版。" width="100%">
</picture>

机器人只会用英文或俄文写评论，图中是英文版。

<details>
<summary>同一条评论的文字版。项目和库都是虚构的，文字则是机器人的真实输出，所以是英文</summary>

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

它不会让 PR 的检查变红，也不会改动任何东西。再次 push 时，更新的还是同一条评论。如果没有库发生变化，它就保持安静。

## 它会提醒什么

| 标记 | 含义 |
|---|---|
| ⬇️ **版本降级** | 某个库的版本变低了，以及是哪个库把它拉低的 |
| 🔀 **版本不一致** | 同一个库，在不同模块里用了两个版本 |
| 🧩 **同系列版本不齐** | Jackson 一半是 2.21，一半是 2.18，这样的组合连它的作者都没测试过 |
| ⚠️ **大版本跳跃** | 版本号的第一位变了：5.2.1 → 6.0.0 |
| 🚨 **版本没变，内容变了** | 版本号还是原来的，校验和、commit 或来源却不同了（npm、Python、GitHub Actions） |
| ⚙️ **安装时执行代码** | 某个包现在会在安装时运行自己的代码（npm、Python） |
| ➕ **新增与移除** | 多了什么，又顺带带进来什么，少了什么 |
| 📦 **用在哪里** | 会进入你的产品，还是只用于测试和开发 |

## 快速开始

把下面的内容保存为 `.github/workflows/verdandi.yml`：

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

这样就可以了。不需要 secrets，不需要注册账号，也不需要服务器。下一个改动依赖的 PR 就会收到评论。

不想用了，删掉这个文件就行。

## 支持的语言

| 语言 | 状态 |
|---|---|
| **Maven** | 已支持 |
| **npm**：TypeScript 和 JavaScript | 已支持，[详见单独的页面](docs/npm.md) |
| **Python**：uv、Poetry、Pipenv、pip | 已支持，[详见单独的页面](docs/python.md) |
| **GitHub Actions**：工作流中的 `uses:` | 已支持，[详见单独的页面](docs/github-actions.md) |
| 脚本 | 计划中 |

另外，Verdandi 正在学着自己创建更新依赖的 PR，把应该一起升级的库放在同一组。

## 可以放心接入

- **两个 job**：一个运行构建，只有读取权限；另一个写评论，从不接触你的代码。[为什么这很重要](docs/two-jobs.md)。
- **支持 fork**：不使用 `pull_request_target`。没有写入权限时，结果会留在工作流运行摘要里。
- **无需安装**：只用 Python 和它的标准库。接入之前，你可以把代码全部读完：Maven 只有一个文件 `verdandi.py`，其他语言再加上 `comparison.py` 和 `ecosystems` 目录。
- **版本固定**：工作流用完整的 commit SHA 调用机器人，机器人自己用到的两个 action 也是这样固定的。

它还很年轻，但我们自己已经在依靠它，它的结果也经过核对：在真实项目上，它的列表与 `mvn dependency:tree` 逐行一致；对于 npm，包名和版本与 `npm query` 一致；对于 uv，则与 `uv export` 一致。每个版本有哪些变化，见[更新日志](CHANGELOG.md)。

## 文档

这些页面只有英文版和俄文版。

| 页面 | 内容 |
|---|---|
| [设置](docs/settings.md) | 所有设置项、一个仓库中有多个构建、升级到新版本、自己运行 |
| [npm](docs/npm.md) | 它在 `package-lock.json` 里查看什么，以及如何只用一个 job 接入 |
| [Python](docs/python.md) | 同样的内容，针对 `uv.lock`、`poetry.lock`、`Pipfile.lock`、`pylock.toml` 和 `requirements.txt` |
| [GitHub Actions](docs/github-actions.md) | `uses:` 中的标签、SHA 和所有者，以及不询问 GitHub 就无从得知的事 |
| [为什么是两个 job](docs/two-jobs.md) | 每个 job 能做什么，以及机器人不信任什么 |
| [同系列版本不齐](docs/families.md) | 它认识的二十个系列，以及哪些情况算正常 |
| [局限](docs/limits.md) | 机器人看不到什么，以及运行一次的开销 |

## 为什么这样设计

这个机器人背后的思路，[Hammerhall Ledger](https://hammerhall.io/en/ledger)（英文）里有一步一步的讲解，还附有你可以自己重做的实验：

- [一项检查需要多少权限](https://hammerhall.io/en/ledger/assurance/4-token-rights)：为什么有两个 job，而且各有各的权限。
- [把 GitHub Actions 固定到完整 SHA](https://hammerhall.io/en/ledger/assurance/5-pinned-actions)：为什么调用机器人要用完整的 SHA，而不是标签。
- [没人读过的许可证](https://hammerhall.io/en/ledger/assurance/9-dependency-license)：一个新的库还会带来什么。机器人会告诉你多了这个库，它的条款则要你自己去读。

## 参与贡献

Hammerhall 内部正在实际使用 Verdandi，我们自己的 PR 也由它来看。项目由一位作者开发，节奏从容：每个 issue 我们都会看，只是回复可能要等一阵子。欢迎到 [issue](https://github.com/Hammerhall/hammerhall-verdandi/issues) 里提想法、报 bug（请用英文或俄文）。写代码之前，也请先开一个 issue：[这里的协作方式](CONTRIBUTING.md)。

发现了漏洞？请[私下报告](SECURITY.md)。

## 名字的由来

Verdandi（薇儿丹蒂）是北欧神话中的诺恩三女神之一，她们纺着命运之线。Urd 是过去，Skuld 是未来，Verdandi 则是此刻正在发生的事。这个机器人看的也是此刻：这个 Pull Request 正在改变什么。

由 [Hammerhall](https://hammerhall.io) 制作。许可证：[Apache 2.0](LICENSE)。

本页是译文，以英文版 [README](README.md) 为准；如有翻译错误，欢迎提 [issue](https://github.com/Hammerhall/hammerhall-verdandi/issues) 指正。
