<img src="docs/pictures/banner.svg" alt="Verdandi: mira qué cambia de verdad un pull request en tus dependencias" width="100%">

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
<a href="https://github.com/Hammerhall/hammerhall-verdandi/releases"><img src="https://img.shields.io/github/v/release/Hammerhall/hammerhall-verdandi?color=3D1C52&amp;label=release" alt="Última versión"></a>
<a href="https://github.com/Hammerhall/hammerhall-verdandi/actions/workflows/checks.yml"><img src="https://github.com/Hammerhall/hammerhall-verdandi/actions/workflows/checks.yml/badge.svg?branch=main" alt="Comprobaciones en main"></a>
<a href="LICENSE"><img src="https://img.shields.io/badge/license-Apache%202.0-3D1C52" alt="Licencia: Apache 2.0"></a>
</p>

<p align="center">
<a href="#inicio-rápido">Inicio rápido</a> &nbsp;|&nbsp;
<a href="#qué-señala">Qué señala</a> &nbsp;|&nbsp;
<a href="#qué-sabe-leer">Qué sabe leer</a> &nbsp;|&nbsp;
<a href="#documentación">Documentación</a>
</p>

Cambias una línea y con ella cambian decenas de bibliotecas. El diff solo muestra esa línea. Verdandi compara el árbol de
dependencias completo, antes y después, y cuenta en el pull request, **en un solo comentario**, qué cambió de verdad:

<picture>
<source media="(prefers-color-scheme: dark)" srcset="docs/pictures/comment-en-dark.png">
<img src="docs/pictures/comment-en-light.png" alt="Comentario del bot: 7 de 8 bibliotecas tienen una versión nueva, 2 se agregaron y 1 bajó de versión. El mismo texto está plegado más abajo." width="100%">
</picture>

El bot escribe en inglés o en ruso; en la imagen, el comentario está en inglés.

<details>
<summary>El mismo comentario en texto. El proyecto y sus bibliotecas son inventados; las palabras son las que el bot escribe de verdad, por eso están en inglés</summary>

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

Nunca pone en rojo el pull request ni modifica nada. Un nuevo push actualiza el mismo comentario. Si no cambió ninguna
biblioteca, el bot guarda silencio.

## Qué señala

| señal | qué te dice |
|---|---|
| ⬇️ **Bajadas de versión** | qué versión bajó y qué biblioteca la arrastró |
| 🔀 **Versiones distintas** | una misma biblioteca con dos versiones, en módulos diferentes |
| 🧩 **Familias desfasadas** | la mitad de Jackson en 2.21 y la otra mitad en 2.18, una mezcla que ni sus autores probaron |
| ⚠️ **Saltos grandes** | cambió la primera cifra de la versión: 5.2.1 → 6.0.0 |
| 🚨 **Misma versión, otro contenido** | la versión es la misma, pero cambió el checksum, el commit o el origen (npm, Python, GitHub Actions) |
| ⚙️ **Código al instalar** | un paquete ahora ejecuta código propio cuando se instala (npm, Python) |
| ➕ **Lo que llega y lo que se va** | qué entró, qué trajo consigo y qué desapareció |
| 📦 **Dónde termina** | en tu producto, o solo en las pruebas y el desarrollo |

## Inicio rápido

Guarda esto como `.github/workflows/verdandi.yml`:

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

Eso es todo. Sin secretos, sin cuenta, sin servidor. El próximo pull request que toque las dependencias recibirá su comentario.

Para quitar el bot, borra el archivo.

## Qué sabe leer

| lenguaje | estado |
|---|---|
| **Maven** | ya funciona |
| **npm**: TypeScript y JavaScript | ya funciona, [tiene su propia página](docs/npm.md) |
| **Python**: uv, Poetry, Pipenv, pip | ya funciona, [tiene su propia página](docs/python.md) |
| **GitHub Actions**: `uses:` en los flujos de trabajo | ya funciona, [tiene su propia página](docs/github-actions.md) |
| Scripts | previsto |

Además, Verdandi está aprendiendo a abrir por su cuenta pull requests de actualización, agrupando lo que debe ir junto.

## Úsalo con tranquilidad

- **Dos jobs.** Uno ejecuta el build y solo puede leer. El otro escribe el comentario y nunca ve tu código.
  [Por qué importa](docs/two-jobs.md).
- **Funciona con forks.** Sin `pull_request_target`: si no hay permiso de escritura, el resultado queda en el resumen de la
  ejecución.
- **Nada que instalar.** Python y su biblioteca estándar. Puedes leerlo todo antes de usarlo: para Maven es un solo archivo,
  `verdandi.py`, y los demás lenguajes suman `comparison.py` y la carpeta `ecosystems`.
- **Versión fijada.** El bot se invoca con el SHA completo de un commit, igual que las dos acciones que utiliza.

Es joven, pero ya contamos con él, y sus resultados están comprobados: en proyectos reales, sus listas coinciden línea por línea
con `mvn dependency:tree`, y los nombres y las versiones coinciden, en npm, con `npm query` y, en uv, con `uv export`. Lo que
cambió de una versión a otra está en el [registro de cambios](CHANGELOG.md).

## Documentación

Estas páginas están solo en inglés y en ruso.

| página | qué contiene |
|---|---|
| [Configuración](docs/settings.md) | todas las opciones, varios builds en un mismo repositorio, versiones nuevas, cómo ejecutarlo por tu cuenta |
| [npm](docs/npm.md) | qué busca en `package-lock.json` y cómo usarlo con un solo job |
| [Python](docs/python.md) | lo mismo para `uv.lock`, `poetry.lock`, `Pipfile.lock`, `pylock.toml` y `requirements.txt` |
| [GitHub Actions](docs/github-actions.md) | etiquetas, SHA y propietarios en `uses:`, y lo que no se puede saber sin preguntarle a GitHub |
| [Por qué dos jobs](docs/two-jobs.md) | qué puede hacer cada job y en qué no confía el bot |
| [Familias desfasadas](docs/families.md) | las veinte familias que conoce y lo que considera normal |
| [Límites](docs/limits.md) | qué no ve el bot y cuánto cuesta una ejecución |

## Por qué está hecho así

Las ideas en las que se apoya el bot se explican paso a paso, con experimentos que puedes repetir, en
[Hammerhall Ledger](https://hammerhall.io/en/ledger) (en inglés):

- [Cuánto acceso necesita una comprobación](https://hammerhall.io/en/ledger/assurance/4-token-rights): por qué hay dos jobs, cada uno
  con sus propios permisos.
- [Fija GitHub Actions a un SHA completo](https://hammerhall.io/en/ledger/assurance/5-pinned-actions): por qué el bot se invoca con
  un SHA completo y no con una etiqueta.
- [La licencia que nadie leyó](https://hammerhall.io/en/ledger/assurance/9-dependency-license): qué más trae consigo una biblioteca
  nueva. El bot muestra que llegó; leer sus condiciones te toca a ti.

## Cómo participar

Verdandi está en uso activo en Hammerhall, donde lee nuestros propios pull requests. Lo desarrolla un solo autor, a un ritmo
tranquilo: todos los issues se leen, aunque la respuesta puede tardar un poco. Las ideas y los informes de errores son bienvenidos
en los [issues](https://github.com/Hammerhall/hammerhall-verdandi/issues), en inglés o en ruso. Antes de escribir código, abre también
uno: [así trabajamos aquí](CONTRIBUTING.md).

Si encuentras una vulnerabilidad, avísanos [en privado](SECURITY.md).

## El nombre

Verdandi es una de las tres nornas de la mitología nórdica, que hilan el destino. Urd es lo que fue, Skuld es lo que será y
Verdandi es lo que está ocurriendo ahora. El bot mira hacia el mismo lugar: lo que este pull request está cambiando.

Hecho por [Hammerhall](https://hammerhall.io). Licencia: [Apache 2.0](LICENSE).

Esta página es una traducción; el texto principal es el [README en inglés](README.md). Si encuentras un error en la traducción,
abre un [issue](https://github.com/Hammerhall/hammerhall-verdandi/issues).
