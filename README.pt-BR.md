<img src="docs/pictures/banner.svg" alt="Verdandi: veja o que um pull request realmente muda nas suas dependências" width="100%">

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
<a href="https://github.com/Hammerhall/hammerhall-verdandi/releases"><img src="https://img.shields.io/github/v/release/Hammerhall/hammerhall-verdandi?color=3D1C52&amp;label=release" alt="Última versão"></a>
<a href="https://github.com/Hammerhall/hammerhall-verdandi/actions/workflows/checks.yml"><img src="https://github.com/Hammerhall/hammerhall-verdandi/actions/workflows/checks.yml/badge.svg?branch=main" alt="Verificações na main"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-3D1C52" alt="Licença: Apache 2.0"></a>
</p>

<p align="center">
<a href="#início-rápido">Início rápido</a> &nbsp;|&nbsp;
<a href="#o-que-ele-aponta">O que ele aponta</a> &nbsp;|&nbsp;
<a href="#o-que-ele-sabe-ler">O que ele sabe ler</a> &nbsp;|&nbsp;
<a href="#documentação">Documentação</a>
</p>

Você muda uma linha e dezenas de bibliotecas mudam junto. O diff mostra só aquela linha. O Verdandi compara a árvore de
dependências inteira, antes e depois, e conta no pull request, **em um único comentário**, o que mudou de verdade:

<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/pictures/comment-en-dark.png">
<img src="docs/pictures/comment-en-light.png" alt="Comentário do bot: 7 de 8 bibliotecas estão em uma nova versão, 2 foram adicionadas e 1 sofreu downgrade. O mesmo texto está recolhido logo abaixo." width="100%">
</picture>

O bot escreve em inglês ou em russo; na imagem, o comentário está em inglês.

<details>
<summary>O mesmo comentário em texto. O projeto e as bibliotecas são inventados; as palavras são as que o bot realmente escreve, por isso em inglês</summary>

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

Ele nunca deixa o pull request vermelho e nunca altera nada. Um novo push atualiza o mesmo comentário. Se nenhuma biblioteca
mudou, o bot fica quieto.

## O que ele aponta

| sinal | o que ele diz |
|---|---|
| ⬇️ **Downgrades** | qual versão baixou e que biblioteca a puxou para baixo |
| 🔀 **Versões diferentes** | a mesma biblioteca com duas versões, em módulos diferentes |
| 🧩 **Famílias fora de sincronia** | metade do Jackson na 2.21 e metade na 2.18, uma mistura que nem os autores testaram |
| ⚠️ **Grandes saltos** | o primeiro número da versão mudou: 5.2.1 → 6.0.0 |
| 🚨 **Mesma versão, outro conteúdo** | a versão é a mesma, mas o checksum, o commit ou a origem mudou (npm, Python, GitHub Actions) |
| ⚙️ **Código na instalação** | um pacote agora executa código próprio ao ser instalado (npm, Python) |
| ➕ **O que entrou e o que saiu** | o que chegou, o que veio junto e o que foi embora |
| 📦 **Onde vai parar** | no seu produto, ou só nos testes e no desenvolvimento |

## Início rápido

Salve isto como `.github/workflows/verdandi.yml`:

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

É só isso. Sem secrets, sem conta, sem servidor. O próximo pull request que mexer nas dependências já recebe o comentário.

Para remover o bot, apague o arquivo.

## O que ele sabe ler

| linguagem | situação |
|---|---|
| **Maven** | já funciona |
| **npm**: TypeScript e JavaScript | já funciona, [veja a página dedicada](docs/npm.md) |
| **Python**: uv, Poetry, Pipenv, pip | já funciona, [veja a página dedicada](docs/python.md) |
| **GitHub Actions**: `uses:` nos workflows | já funciona, [veja a página dedicada](docs/github-actions.md) |
| Scripts | planejado |

Além disso, o Verdandi está aprendendo a abrir sozinho pull requests de atualização, agrupando o que deve andar junto.

## Pode adicionar sem medo

- **Dois jobs.** Um executa o build e só pode ler. O outro escreve o comentário e nunca vê o seu código.
  [Por que isso importa](docs/two-jobs.md).
- **Funciona com forks.** Sem `pull_request_target`: quando não há permissão de escrita, o resultado fica no resumo da execução.
- **Nada para instalar.** Só Python e a biblioteca padrão. Dá para ler tudo antes de adicionar: para Maven é um único arquivo,
  `verdandi.py`, e as outras linguagens acrescentam `comparison.py` e a pasta `ecosystems`.
- **Versão fixada.** O bot é chamado pelo SHA completo de um commit, e o mesmo vale para as duas actions que ele usa.

Ele ainda é novo, mas já contamos com ele, e os resultados foram conferidos: em projetos reais, as listas batem linha por linha
com `mvn dependency:tree`, e os nomes e as versões batem, no npm, com `npm query` e, no uv, com `uv export`. O que mudou de uma
versão para outra está no [changelog](CHANGELOG.md).

## Documentação

Estas páginas existem apenas em inglês e em russo.

| página | o que tem lá |
|---|---|
| [Configurações](docs/settings.md) | todas as configurações, vários builds em um só repositório, novas versões, como executar por conta própria |
| [npm](docs/npm.md) | o que ele procura no `package-lock.json` e como adicioná-lo com um único job |
| [Python](docs/python.md) | o mesmo para `uv.lock`, `poetry.lock`, `Pipfile.lock`, `pylock.toml` e `requirements.txt` |
| [GitHub Actions](docs/github-actions.md) | tags, SHAs e donos em `uses:`, e o que não dá para saber sem perguntar ao GitHub |
| [Por que dois jobs](docs/two-jobs.md) | o que cada job pode fazer e no que o bot não confia |
| [Famílias fora de sincronia](docs/families.md) | as vinte famílias que ele conhece e o que ele considera normal |
| [Limites](docs/limits.md) | o que o bot não vê e quanto custa uma execução |

## Por que ele é feito assim

As ideias por trás do bot são explicadas passo a passo, com experimentos que você pode repetir, no
[Hammerhall Ledger](https://hammerhall.io/en/ledger) (em inglês):

- [De quanto acesso uma verificação precisa](https://hammerhall.io/en/ledger/assurance/4-token-rights): por que são dois jobs, cada
  um com as suas permissões.
- [Fixe as GitHub Actions em um SHA completo](https://hammerhall.io/en/ledger/assurance/5-pinned-actions): por que o bot é chamado
  por um SHA completo, e não por uma tag.
- [A licença que ninguém leu](https://hammerhall.io/en/ledger/assurance/9-dependency-license): o que mais uma biblioteca nova traz
  consigo. O bot mostra que ela chegou; ler os termos dela é com você.

## Como participar

O Verdandi está em uso ativo na Hammerhall, onde lê os nossos próprios pull requests. Um único autor o desenvolve, em um ritmo
tranquilo: toda issue é lida, mas a resposta pode demorar um pouco. Ideias e relatos de bugs são bem-vindos nas
[issues](https://github.com/Hammerhall/hammerhall-verdandi/issues), em inglês ou em russo. Antes de escrever código, abra uma
também: [como as coisas funcionam aqui](CONTRIBUTING.md).

Encontrou uma vulnerabilidade? Relate [de forma privada](SECURITY.md).

## O nome

Verdandi é uma das três Nornas da mitologia nórdica, que fiam os fios do destino. Urd é o que foi, Skuld é o que será, e
Verdandi é o que está acontecendo agora. O bot olha para o mesmo lugar: para o que este pull request está mudando.

Feito pela [Hammerhall](https://hammerhall.io). Licença: [Apache 2.0](LICENSE).

Esta página é uma tradução; o texto principal é o [README em inglês](README.md). Achou um erro na tradução? Abra uma
[issue](https://github.com/Hammerhall/hammerhall-verdandi/issues).
